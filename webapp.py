"""Same-origin Mini App. No admin API, no demo logins and no public database files."""

import asyncio
import logging
import time
from pathlib import Path
from collections import OrderedDict
from urllib.parse import parse_qsl

from aiohttp import web
from aiogram.utils.web_app import safe_parse_webapp_init_data

import config
from core import wallets
from core.db import db, setting, user_record
from core.links import unseal
from core.utils import money
from services import orders
from services.exchange import max_exchange_for_balance

DIST = Path(__file__).resolve().parent / "frontend" / "dist"
PAGE = 20
USER = web.RequestKey("telegram_user") if hasattr(web, "RequestKey") else "telegram_user"
routes = web.RouteTableDef()


def authenticate(raw):
    try:
        if not raw or len(raw) > 7500:
            raise ValueError
        pairs = parse_qsl(raw, keep_blank_values=True, strict_parsing=True, max_num_fields=32)
        if len(pairs) != len(dict(pairs)):
            raise ValueError
        init = safe_parse_webapp_init_data(config.BOT_TOKEN, raw)
        age = time.time() - init.auth_date.timestamp()
        if not init.user or init.user.id <= 0 or not -30 <= age <= config.WEBAPP_AUTH_TTL:
            raise ValueError
        return init.user
    except (ValueError, TypeError, OverflowError, KeyError) as exc:
        raise orders.OrderError("Откройте Mini App заново из личного чата с ботом.", 401) from exc


def _limit(buckets, key, cap):
    window = int(time.monotonic() // 60)
    stamp, hits = buckets.get(key, (window, 0))
    hits = hits + 1 if stamp == window else 1
    if hits > cap:
        raise orders.OrderError("Слишком много запросов. Подождите минуту.", 429)
    buckets[key] = (window, hits)
    buckets.move_to_end(key)
    if len(buckets) > 20000:
        buckets.popitem(last=False)


def middleware():
    buckets = OrderedDict()

    @web.middleware
    async def guard(request, handler):
        try:
            if request.path.startswith("/api/"):
                auth = request.headers.get("Authorization", "")
                user = authenticate(auth[4:] if auth.startswith("tma ") else "")
                request[USER] = user
                _limit(buckets, (user.id, "all"), 120)
                if request.method == "POST":
                    _limit(buckets, (user.id, "write"), 35)
            response = await handler(request)
        except orders.OrderError as exc:
            response = web.json_response({"error": str(exc)}, status=exc.status)
        except web.HTTPException:
            raise
        except Exception as exc:
            logging.error("Mini App request failed (%s)", type(exc).__name__)
            response = web.json_response(
                {"error": "Сервис временно недоступен. Проверьте историю обменов."}, status=500
            )
        response.headers.update(
            {
                "Cache-Control": "no-store"
                if not request.path.startswith("/assets/")
                else "public, max-age=31536000, immutable",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": (
                    "default-src 'self'; script-src 'self' https://telegram.org; style-src 'self' 'unsafe-inline'; "
                    "img-src 'self' data:; font-src 'self' data:; connect-src 'self'; object-src 'none'; "
                    "base-uri 'none'; form-action 'none'; frame-ancestors 'self' https://web.telegram.org https://*.telegram.org"
                ),
            }
        )
        return response

    return guard


@routes.get("/")
async def index(request):
    return web.FileResponse(DIST / "index.html")


@routes.get("/api/me")
async def me(request):
    user = request[USER]
    user_record(user)
    with db() as con:
        stats = con.execute(
            """SELECT COUNT(*) AS count, COALESCE(ROUND(SUM(amount),6),0) AS volume
            FROM exchanges WHERE user_id=? AND status='completed'""",
            (user.id,),
        ).fetchone()
    return web.json_response(
        {
            "user": {
                "id": str(user.id),
                "name": " ".join(filter(None, (user.first_name, user.last_name))),
                "username": user.username,
                "count": stats["count"],
                "volume": money(stats["volume"]),
            },
            "support": config.SUPPORT_USERNAME.lstrip("@"),
            "directions": [
                orders.direction_info(d) for d in wallets.DIRECTIONS if setting(f"enabled_{d}") == "1"
            ],
        }
    )


@routes.get("/api/reserves")
async def reserves(request):
    async def fetch(code):
        direction = next(d for d in wallets.DIRECTIONS if d[2] == code)
        try:
            return await asyncio.wait_for(orders.reserve(direction), 10)
        except (orders.OrderError, asyncio.TimeoutError):
            return None

    values = await asyncio.gather(*(fetch(c) for c in wallets.CODES))
    balances = dict(zip(wallets.CODES, values))
    return web.json_response(
        {
            "balances": {k: money(v) if v is not None else None for k, v in balances.items()},
            "maximums": {
                d: money(max_exchange_for_balance(balances[d[2]], d))
                for d in wallets.DIRECTIONS
                if balances[d[2]] is not None and setting(f"enabled_{d}") == "1"
            },
            "asOf": orders.now().isoformat(),
        }
    )


def order_json(row, *, details=True):
    data = {
        k: row[k]
        for k in (
            "id",
            "direction",
            "status",
            "created_at",
            "updated_at",
            "expires_at",
            "service_fee",
            "check_fee",
            "rate",
        )
    }
    data.update({k: money(row[k]) for k in ("amount", "fee", "payout")})
    data["has_invoice"] = bool(row["source_invoice"])
    if details:
        if row["status"] == "waiting_payment" and not orders.invoice_expired(row):
            data["pay_url"] = unseal(row["payment_link"])
        elif row["status"] == "completed":
            data["receipt_url"] = unseal(row["receipt_link"])
    return data


@routes.get("/api/orders")
async def history(request):
    uid = request[USER].id
    cursor = request.query.get("before")
    params = [uid]
    clause = ""
    if cursor:
        prev = orders.find_order(cursor, uid)
        clause = "AND (created_at, id) < (?, ?)"
        params.extend((prev["created_at"], prev["id"]))
    with db() as con:
        rows = con.execute(
            f"""SELECT * FROM exchanges WHERE user_id=? {clause}
            ORDER BY created_at DESC, id DESC LIMIT ?""",
            (*params, PAGE + 1),
        ).fetchall()
    return web.json_response(
        {"items": [order_json(r, details=False) for r in rows[:PAGE]], "more": len(rows) > PAGE}
    )


@routes.post("/api/orders")
async def create(request):
    try:
        body = await request.json()
        if not isinstance(body, dict) or set(body) != {"direction", "amount"}:
            raise ValueError
        if not isinstance(body["direction"], str) or not isinstance(body["amount"], str):
            raise ValueError
    except (ValueError, TypeError, RecursionError) as exc:
        raise orders.OrderError("Проверьте сумму и направление.") from exc
    row = await orders.create_draft(request[USER].id, body["direction"], body["amount"])
    return web.json_response(order_json(row), status=201)


@routes.get("/api/orders/{id:[a-f0-9]{20}}")
async def details(request):
    return web.json_response(order_json(orders.find_order(request.match_info["id"], request[USER].id)))


@routes.post("/api/orders/{id:[a-f0-9]{20}}/{action:invoice|check|cancel}")
async def action(request):
    user, oid, operation = request[USER], request.match_info["id"], request.match_info["action"]
    if operation == "invoice":
        row = await orders.create_invoice(user, oid)
    elif operation == "check":
        row = await orders.check_payment(user.id, oid)
    else:
        row = orders.cancel_order(user.id, oid)
    return web.json_response(order_json(row))


def create_app():
    if not (DIST / "index.html").is_file():
        raise RuntimeError("Не найдена сборка Mini App. Выполните npm ci и npm run build в frontend.")
    app = web.Application(middlewares=[middleware()], client_max_size=4096)
    app.add_routes(routes)
    app.router.add_static("/assets/", DIST / "assets", show_index=False, follow_symlinks=False)
    return app
