import asyncio
from decimal import Decimal
from unittest.mock import AsyncMock
from zipfile import ZipFile
from io import BytesIO

import pytest

import config
from conftest import auth
from core.db import db, init_db, set_setting
from core.links import unseal
from core.loader import bot
from core.utils import sync_admins_from_config
from core.wallets import DIRECTIONS
from services import backup, exchange, orders, payments
from ui.keyboards import main_keyboard


async def test_authentication(client):
    for headers in [
        {},
        auth(age=4000),
        auth(age=-300),
        auth(user=False),
        auth(uid=0),
        {"Authorization": auth()["Authorization"] + "&user=x"},
        {"Authorization": auth()["Authorization"].replace("ivan", "nope")},
    ]:
        assert (await client.get("/api/me", headers=headers)).status == 401
    res = await client.get("/api/me", headers=auth())
    assert res.status == 200
    assert res.headers["Cache-Control"] == "no-store"
    assert (await res.json())["user"]["name"] == "Иван Тестов"


async def test_static_and_no_admin_routes(client):
    html = await (await client.get("/")).text()
    assert "telegram.org/js/telegram-web-app.js" in html
    assert "SECRET" not in html and config.BOT_TOKEN not in html
    for url in (
        "/admin",
        "/api/admin",
        "/api/settings",
        "/bot.db",
        "/.env",
        "/config.py",
        "/assets/config.py",
    ):
        assert (await client.get(url, headers=auth(71001))).status == 404


def test_keyboard(monkeypatch):
    sync_admins_from_config()
    kb = main_keyboard(12345).inline_keyboard
    assert kb[0][0].callback_data == "exchange"
    assert kb[1][0].callback_data == "reserves" and kb[1][1].url == "https://t.me/support_test"
    assert kb[2][0].web_app.url == config.MINI_APP_URL
    assert len(main_keyboard(12345, private=False).inline_keyboard) == 2
    admin = main_keyboard(71001).inline_keyboard
    assert admin[2][0].callback_data == "admin" and admin[3][0].web_app
    monkeypatch.setattr(config, "MINI_APP_URL", "")
    assert len(main_keyboard(12345).inline_keyboard) == 2


async def test_limits_and_tariffs(client, monkeypatch):
    set_setting("enabled_x2c", "0")
    set_setting("fee_gt_50_l2x", "1.25")
    set_setting("min_amount", "0.02")
    set_setting("max_amount", "12000")
    me = await (await client.get("/api/me", headers=auth())).json()
    dirs = {d["id"]: d for d in me["directions"]}
    assert "x2c" not in dirs
    assert dirs["l2x"] == dict(id="l2x", min="0.1", max="10000", low="3", high="1.25", check="0")
    assert dirs["l2c"]["check"] == "3"
    assert orders.validate("c2x", "50")[-1] == Decimal("1.5")
    assert orders.validate("c2x", "50,000001")[-1] == Decimal("1")
    assert orders.validate("l2x", "100")[-1] == Decimal("1.25")
    assert orders.validate("x2l", "20.123456")[-1] == Decimal("0.603703")
    assert exchange.max_exchange_for_balance(Decimal("97"), "c2x") == Decimal("98.979591")
    assert exchange.max_exchange_for_balance(Decimal("97"), "l2x") == Decimal("98.22")
    for d, amount in [
        ("l2c", "0.05"),
        ("l2x", "10001"),
        ("l2c", "12.123"),
        ("x2c", "1"),
        ("c2c", "1"),
        ("x2l", "0"),
        ("c2x", "-1"),
        ("x2l", "NaN"),
        ("c2x", "Infinity"),
        ("x2l", "2.1234567"),
        ("c2x", "1e12"),
        ("c2x", 123),
        ("x2l", ""),
    ]:
        response = await client.post("/api/orders", headers=auth(), json={"direction": d, "amount": amount})
        assert response.status in (400, 409), (d, amount, await response.text())
    for bad in [{}, None, {"amount": "10", "direction": "c2x", "user_id": 8888}, ["bad"]]:
        res = await client.post("/api/orders", headers=auth(), json=bad)
        assert res.status == 400


async def test_partial_reserves(client, monkeypatch):
    async def balance(currency):
        if currency == "lave":
            raise RuntimeError("SECRET")
        return Decimal("10")

    monkeypatch.setattr(payments, "api_balance", balance)
    result = await (await client.get("/api/reserves", headers=auth())).json()
    assert result["balances"] == {"l": None, "c": "10", "x": "10"}
    assert "x2l" not in result["maximums"]
    assert result["maximums"]["c2x"] == "10.309278"
    for d, code in [("x2l", 503), ("c2x", 409)]:
        res = await client.post("/api/orders", headers=auth(), json={"direction": d, "amount": "100"})
        assert res.status == code and "SECRET" not in await res.text()


def provider_mock(monkeypatch):
    state = {"paid": False, "balance": "1000", "checks": 0, "invoices": 0}

    async def fake(method, url, headers=None, payload=None, params=None):
        await asyncio.sleep(0.001)
        if url.endswith("/getBalance"):
            return {"ok": True, "result": [{"currency_code": "USDT", "available": state["balance"]}]}
        if url.endswith("/balances"):
            return [{"currency": "USDT", "available": state["balance"]}]
        if url.endswith("/me"):
            return {"ok": True, "data": {"balances": {"USD": state["balance"]}}}
        if method == "POST" and url.endswith(("/createInvoice", "/invoices")):
            state["invoices"] += 1
            state["id"] = (
                payload.get("clientInvoiceId") or payload.get("order_id") or payload.get("payload")
            )
            state["amount"] = payload.get("amount") or payload["priceAmount"]
            obj = {
                "id": "123",
                "invoice_id": "123",
                "pay_url": "https://t.me/invoice",
                "links": {"telegramBotLink": "https://t.me/invoice"},
            }
            if "c.invalid" in url:
                return {"ok": True, "result": obj}
            if "l.invalid" in url:
                return {"ok": True, "data": obj}
            return obj
        if method == "GET" and url.endswith(("/getInvoices", "/invoice", "/invoices/123")):
            obj = {
                "status": "paid" if state["paid"] else "active",
                "invoice_id": "123",
                "id": "123",
                "payload": state["id"],
                "order_id": state["id"],
                "clientInvoiceId": state["id"],
                "amount": state["amount"],
                "asset": "USDT",
                "priceAmount": state["amount"],
                "priceCurrency": "USDT",
            }
            if "c.invalid" in url:
                return {"ok": True, "result": {"items": [obj]}}
            if "l.invalid" in url:
                return {"ok": True, "data": obj}
            return obj
        if method == "POST" and url.endswith(("/cheques", "/createCheck")):
            state["checks"] += 1
            state["payout"] = payload["amount"]
            link = "https://t.me/test_receipt"
            if "c.invalid" in url:
                return {"ok": True, "result": {"check_id": 900, "bot_check_url": link}}
            if "l.invalid" in url:
                return {"ok": True, "data": {"id": "900", "url": link}}
            return {"chequeId": 900, "links": {"telegramMiniAppLink": link}}
        raise AssertionError(url)

    monkeypatch.setattr(payments, "request_json", fake)
    return state


@pytest.mark.parametrize("direction", DIRECTIONS)
async def test_six_routes(client, monkeypatch, direction):
    state = provider_mock(monkeypatch)
    headers = auth()
    await client.get("/api/me", headers=headers)
    response = await client.post(
        "/api/orders", headers=headers, json={"direction": direction, "amount": "100,00"}
    )
    assert response.status == 201
    quote = await response.json()
    url = "/api/orders/" + quote["id"]
    expected = "95" if direction[2] == "c" else "98"
    assert quote["payout"] == expected and quote["status"] == "awaiting_payment"
    assert (await client.get(url, headers=auth(222))).status == 404
    for action in ("invoice", "check", "cancel"):
        assert (await client.post(url + "/" + action, headers=auth(222))).status == 404
    invoice = await (await client.post(url + "/invoice", headers=headers)).json()
    assert invoice["status"] == "waiting_payment" and invoice["pay_url"] == "https://t.me/invoice"
    assert (await (await client.post(url + "/check", headers=headers)).json())[
        "status"
    ] == "waiting_payment"
    state["paid"] = True
    state["amount"] = "0.10"
    assert (await (await client.post(url + "/check", headers=headers)).json())[
        "status"
    ] == "waiting_payment"
    state["amount"] = "100"
    receipt = await (await client.post(url + "/check", headers=headers)).json()
    assert receipt["status"] == "completed" and receipt["receipt_url"] == "https://t.me/test_receipt"
    assert state["payout"] == expected
    await client.post(url + "/check", headers=headers)
    assert state["invoices"] == state["checks"] == 1
    assert bot.send_message.await_count == 2
    saved = orders.find_order(quote["id"], 12345)
    assert "t.me" not in saved["receipt_link"] and "t.me" not in saved["payment_link"]
    assert unseal(saved["receipt_link"]) == receipt["receipt_url"]
    profile = (await (await client.get("/api/me", headers=headers)).json())["user"]
    assert profile["count"] == 1 and profile["volume"] == "100"
    history = await (await client.get("/api/orders", headers=headers)).json()
    assert len(history["items"]) == 1 and "receipt_url" not in history["items"][0]
    assert not (await (await client.get("/api/orders", headers=auth(222))).json())["items"]
    assert (await client.get(url, headers=auth(222))).status == 404


async def test_chat_and_web_concurrently(user, monkeypatch, client):
    state = provider_mock(monkeypatch)
    oid = (await orders.create_draft(user.id, "c2x", "10"))["id"]
    url = "/api/orders/" + oid
    await asyncio.gather(orders.create_invoice(user, oid), client.post(url + "/invoice", headers=auth()))
    assert state["invoices"] == 1
    state["paid"] = True
    await asyncio.gather(orders.check_payment(user.id, oid), client.post(url + "/check", headers=auth()))
    assert state["checks"] == 1
    assert orders.find_order(oid, user.id)["status"] == "completed"
    with db() as con:
        assert con.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1


async def test_changed_settings_and_reserve(user, monkeypatch):
    state = provider_mock(monkeypatch)
    oid = (await orders.create_draft(user.id, "c2x", "100"))["id"]
    for k, v in [("enabled_c2x", "0"), ("fee_gt_50", "3"), ("max_amount", "80")]:
        before = orders.setting(k)
        set_setting(k, v)
        with pytest.raises(orders.OrderError):
            await orders.create_invoice(user, oid)
        set_setting(k, before)
    state["balance"] = "1"
    with pytest.raises(orders.OrderError):
        await orders.create_invoice(user, oid)
    assert not state["invoices"]


async def test_cancellation_late_payment_and_pending(user, monkeypatch):
    state = provider_mock(monkeypatch)
    oid = (await orders.create_draft(user.id, "x2c", "10"))["id"]
    await orders.create_invoice(user, oid)
    assert orders.cancel_order(user.id, oid)["status"] == "cancelled"
    state.update(paid=True, balance="0")
    result = await orders.check_payment(user.id, oid)
    assert result["status"] == "payout_pending"
    assert not state["checks"]
    assert bot.send_message.await_count == 2


async def test_provider_errors(user, monkeypatch):
    state = provider_mock(monkeypatch)
    oid = (await orders.create_draft(user.id, "l2x", "10"))["id"]
    monkeypatch.setattr(payments, "lave_create_invoice", AsyncMock(side_effect=TimeoutError("SECRET")))
    with pytest.raises(orders.OrderError) as exc:
        await orders.create_invoice(user, oid)
    assert "SECRET" not in str(exc.value)
    assert orders.find_order(oid, user.id)["status"] == "invoice_failed"
    oid = (await orders.create_draft(user.id, "c2x", "10"))["id"]
    await orders.create_invoice(user, oid)
    state["paid"] = True
    monkeypatch.setattr(exchange, "xrocket_cheque", AsyncMock(side_effect=TimeoutError()))
    assert (await orders.check_payment(user.id, oid))["status"] == "payout_pending"
    await orders.check_payment(user.id, oid)
    assert exchange.xrocket_cheque.await_count == 1


async def test_telegram_unavailable(user, monkeypatch):
    state = provider_mock(monkeypatch)
    oid = (await orders.create_draft(user.id, "c2x", "10"))["id"]
    await orders.create_invoice(user, oid)
    state["paid"] = True
    bot.send_message.side_effect = RuntimeError("chat unavailable")
    result = await orders.check_payment(user.id, oid)
    assert result["status"] == "completed" and unseal(result["receipt_link"])


def test_upgrade_and_export(monkeypatch, tmp_path):
    with db() as con:
        con.execute("DROP TABLE exchanges")
        con.execute("""CREATE TABLE exchanges(id TEXT PRIMARY KEY, user_id INTEGER, direction TEXT, amount REAL,
                    fee REAL,payout REAL,source_invoice TEXT,payout_id TEXT,status TEXT,created_at TEXT,updated_at TEXT)""")
        con.execute("INSERT INTO exchanges(id,user_id,amount) VALUES('legacy',12345,50)")
        con.execute("CREATE TABLE payment_tokens (token TEXT)")
        con.execute("INSERT INTO payment_tokens VALUES('OLD-KEY-123')")
    init_db()
    init_db()
    assert orders.find_order("legacy", 12345)["amount"] == 50
    monkeypatch.setattr(backup, "PROJECT_ROOT", str(tmp_path))
    (tmp_path / ".env").write_text("MY-SECRET")
    raw, _ = backup.build_project_archive()
    with ZipFile(BytesIO(raw)) as z:
        assert ".env" not in z.namelist()
        for name in z.namelist():
            assert b"OLD-KEY-123" not in z.read(name)


async def test_expired_not_reissued_and_late_payment_verified(client, user, monkeypatch):
    fake = provider_mock(monkeypatch)
    oid = (await orders.create_draft(user.id, "x2l", "5"))["id"]
    await orders.create_invoice(user, oid)
    with db() as con:
        con.execute("UPDATE exchanges SET expires_at='2001-01-01T00:00:00+00:00' WHERE id=?", (oid,))
    url = "/api/orders/" + oid
    assert "pay_url" not in await (await client.get(url, headers=auth())).json()
    assert (await client.post(url + "/invoice", headers=auth())).status == 409
    fake["paid"] = True
    response = await (await client.post(url + "/check", headers=auth())).json()
    assert response["status"] == "completed"
    assert fake["invoices"] == fake["checks"] == 1


async def test_history_pagination_and_ownership(client, user):
    with db() as con:
        for index in range(25):
            con.execute(
                """INSERT INTO exchanges(id,user_id,amount,fee,payout,status,direction,created_at)
                           VALUES(?,?,1,0,1,'completed','x2c','2026-01-01T00:00:00+00:00')""",
                (f"{index:020x}", user.id),
            )
    first = await (await client.get("/api/orders", headers=auth())).json()
    assert len(first["items"]) == 20 and first["more"]
    url = "/api/orders?before=" + first["items"][-1]["id"]
    assert (await client.get(url, headers=auth(222))).status == 404
    last = await (await client.get(url, headers=auth())).json()
    assert len(last["items"]) == 5 and not last["more"]
    assert len({o["id"] for o in first["items"] + last["items"]}) == 25


async def test_payment_secrets_never_exported(monkeypatch, tmp_path, user):
    state = provider_mock(monkeypatch)
    oid = (await orders.create_draft(user.id, "x2c", "5"))["id"]
    await orders.create_invoice(user, oid)
    state["paid"] = True
    row = await orders.check_payment(user.id, oid)
    monkeypatch.setattr(backup, "PROJECT_ROOT", str(tmp_path))
    raw, _ = backup.build_project_archive()
    with ZipFile(BytesIO(raw)) as z:
        for name in z.namelist():
            dumped = z.read(name)
            assert row["receipt_link"].encode() not in dumped
            assert row["payment_link"].encode() not in dumped
            assert b"SECRET-C" not in dumped and b"https://t.me/test_receipt" not in dumped
    assert unseal(orders.find_order(oid, user.id)["receipt_link"]) == "https://t.me/test_receipt"


async def test_zero_and_usdt_balance(monkeypatch):
    monkeypatch.setattr(payments, "request_json", AsyncMock(return_value={"ok": True, "result": []}))
    assert await orders.reserve("x2c") == Decimal(0)
    monkeypatch.setattr(
        payments, "lave_request", AsyncMock(return_value={"balances": {"USDT": "11.25", "USD": "12"}})
    )
    assert await orders.reserve("x2l") == Decimal("11.25")
