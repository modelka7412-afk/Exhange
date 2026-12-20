import json
import logging
from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN
from html import escape

import config
from core.db import db, setting
from core.loader import bot
from core.links import seal
from core.utils import money
from core import wallets
from services.payments import api_balance, cryptobot_create_check, lave_create_cheque, xrocket_cheque

CRYPTOBOT_CHECK_FEE_RATE = Decimal("0.03")


def fee_pair(direction=None):
    le = setting(f"fee_le_50_{direction}") if direction else None
    gt = setting(f"fee_gt_50_{direction}") if direction else None
    return (le if le is not None else setting("fee_le_50")), (
        gt if gt is not None else setting("fee_gt_50")
    )


def fee_rate(amount, direction=None):
    le, gt = fee_pair(direction)
    return Decimal(le if amount <= Decimal("50") else gt) / Decimal("100")


def exchange_fees(amount, direction, rate=None):
    if rate is None:
        rate = fee_rate(amount, direction)
    service_fee = (amount * rate).quantize(Decimal("0.000001"), rounding=ROUND_DOWN)
    check_fee = Decimal("0")
    if wallets.split(direction)[1] == "c":
        check_fee = (amount * CRYPTOBOT_CHECK_FEE_RATE).quantize(Decimal("0.000001"), rounding=ROUND_DOWN)
    return service_fee, check_fee, service_fee + check_fee


def max_exchange_for_balance(balance, direction):
    # Search both fee tiers independently. A change of rate can lower the payout
    # when the amount crosses 50. Laveshka accepts only whole cents on input.
    scale = 100 if direction[0] == "l" else 1_000_000
    cap = Decimal(setting("max_amount"))
    if direction[0] == "l":
        cap = min(cap, Decimal("10000"))
    upper = int(cap * scale)
    lower_rate, upper_rate = fee_pair(direction)
    check_rate = CRYPTOBOT_CHECK_FEE_RATE if direction[2] == "c" else Decimal(0)
    balance = Decimal(str(balance)).quantize(Decimal("0.000001"), rounding=ROUND_DOWN)
    for low, high, percent in (
        (50 * scale + 1, upper, upper_rate),
        (1, min(50 * scale, upper), lower_rate),
    ):
        rate = Decimal(percent) / 100
        net = 1 - rate - check_rate
        if low > high or net <= 0:
            continue
        # Fees round down independently, so the true payout is always >= amount*net.
        # Start at the theoretical ceiling and back off by the necessary microsteps.
        high = min(high, int(balance * scale / net))
        while high >= low:
            amount = Decimal(high) / scale
            payout = amount - exchange_fees(amount, direction, rate)[2]
            if payout <= balance:
                return amount
            # A fee cannot increase as the send amount shrinks.
            high -= max(1, int((payout - balance) * scale))
    return Decimal(0)


async def _notify(user_id, text):
    try:
        await bot.send_message(user_id, text)
    except Exception:
        logging.warning("Could not deliver Telegram notification to %s", user_id)


async def process_payout(exchange_id, user_id):
    with db() as con:
        row = con.execute(
            "SELECT * FROM exchanges WHERE id=? AND user_id=?", (exchange_id, user_id)
        ).fetchone()
    if not row or row["status"] != "paid":
        return

    amount = Decimal(str(row["payout"]))
    src_code, dst_code = wallets.split(row["direction"])
    destination_currency = wallets.key(dst_code)
    destination_name = wallets.name(dst_code)

    try:
        available = await api_balance(destination_currency)
        if not available.is_finite():
            raise ValueError("Invalid reserve")
    except Exception:
        logging.warning("Could not verify live reserve before payout")
        available = Decimal("-1")

    if not available.is_finite() or available < amount or amount <= 0:
        with db() as con:
            pending = con.execute(
                "UPDATE exchanges SET status=?,updated_at=? WHERE id=? AND status=?",
                ("payout_pending", datetime.now(timezone.utc).isoformat(), exchange_id, "paid"),
            )
        if pending.rowcount != 1:
            return
        message = (
            '<b><tg-emoji emoji-id="5778527486270770928">❌</tg-emoji> ОПЛАТА ПОДТВЕРЖДЕНА, НО НУЖНА ПРОВЕРКА РЕЗЕРВА</b>\n\n'
            f"Сейчас недостаточно средств для выплаты <b>{money(amount)} USDT</b> в {destination_name}.\n"
            f"Доступно: <b>{money(max(available, Decimal('0')))} USDT</b>.\n\n"
            f"Заявка <code>{exchange_id}</code> передана администратору. Не оплачивайте повторно."
        )
        await _notify(user_id, message)
        for admin_id in config.ADMIN_IDS:
            try:
                await bot.send_message(
                    admin_id,
                    '<b><tg-emoji emoji-id="5778527486270770928">❌</tg-emoji> ПРОВЕРЬТЕ РЕЗЕРВ ДЛЯ ВЫПЛАТЫ</b>\n'
                    f"Заявка: <code>{exchange_id}</code>\nПользователь: <code>{user_id}</code>\n"
                    f"Требуется: <b>{money(amount)} USDT</b> ({destination_name})\n"
                    f"Доступно по API: <b>{money(max(available, Decimal('0')))} USDT</b>",
                )
            except Exception:
                pass
        return

    with db() as con:
        claimed = con.execute(
            "UPDATE exchanges SET status=?,updated_at=? WHERE id=? AND status=?",
            ("payout_processing", datetime.now(timezone.utc).isoformat(), exchange_id, "paid"),
        )
    if claimed.rowcount != 1:
        return

    try:
        if dst_code == "x":
            link, result = await xrocket_cheque(amount, exchange_id)
            payout_id = str(result.get("chequeId", ""))
        elif dst_code == "l":
            link, result = await lave_create_cheque(amount, exchange_id)
            payout_id = str(result.get("id", ""))
        else:
            link, result = await cryptobot_create_check(amount, exchange_id)
            payout_id = str(result.get("check_id", result.get("id", "")))
        receipt = (
            f"{wallets.tag(dst_code)} <b>ВАШ ЧЕК {wallets.name(dst_code).upper()} ГОТОВ</b>\n\n"
            f"Сумма: <b>{money(amount)} USDT</b>\n"
            f'<a href="{escape(link, quote=True)}">Активировать чек</a>'
        )

        with db() as con:
            con.execute(
                "UPDATE exchanges SET status=?,payout_id=?,receipt_link=?,updated_at=? WHERE id=? AND status=?",
                (
                    "completed",
                    payout_id,
                    seal(link),
                    datetime.now(timezone.utc).isoformat(),
                    exchange_id,
                    "payout_processing",
                ),
            )
            con.execute(
                "INSERT INTO events(user_id,kind,amount,details,created_at) VALUES(?,?,?,?,?)",
                (
                    user_id,
                    "exchange_completed",
                    float(row["amount"]),
                    json.dumps({"exchange_id": exchange_id, "fee": row["fee"], "payout": row["payout"]}),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )

        await _notify(user_id, receipt)
        for admin_id in config.ADMIN_IDS:
            try:
                with db() as con:
                    user_row = con.execute(
                        "SELECT username, first_name FROM users WHERE id=?", (user_id,)
                    ).fetchone()
                username = (
                    ("@" + user_row["username"]) if user_row and user_row["username"] else "не указан"
                )
                first_name = escape(user_row["first_name"] or "не указано") if user_row else "не указано"
                source = wallets.named(src_code)
                destination = wallets.named(dst_code)
                created_at = row["created_at"] or ""
                try:
                    order_time = (
                        datetime.fromisoformat(created_at)
                        .astimezone(timezone.utc)
                        .strftime("%d.%m.%Y %H:%M:%S UTC")
                    )
                except (ValueError, TypeError):
                    order_time = created_at or "не указано"
                await bot.send_message(
                    admin_id,
                    '<b><tg-emoji emoji-id="5825794181183836432">✔️</tg-emoji> ОРДЕР: ОБМЕН ЗАВЕРШЁН</b>\n'
                    "<i>━━━━━━━━━━━━━━━━━</i>\n\n"
                    f'<tg-emoji emoji-id="5985433648810171091">🏷</tg-emoji> Заявка: <code>{exchange_id}</code>\n'
                    f'<tg-emoji emoji-id="5985616167740379273">⏰</tg-emoji> Время заявки: <b>{order_time}</b>\n\n'
                    f'<tg-emoji emoji-id="5883964170268840032">👤</tg-emoji> Пользователь: <b>{first_name}</b> ({username})\n'
                    f'<tg-emoji emoji-id="5886505193180239900">🔓</tg-emoji> Telegram ID: <code>{user_id}</code>\n\n'
                    f'<tg-emoji emoji-id="5879585266426973039">🌐</tg-emoji> Направление: <b>{source} → {destination}</b>\n'
                    f'<tg-emoji emoji-id="5406841020769936275">☺️</tg-emoji> Сумма обмена: <b>{money(row["amount"])} USDT</b>\n'
                    f'<tg-emoji emoji-id="5406841020769936275">☺️</tg-emoji> Комиссия: <b>{money(row["fee"])} USDT</b>\n'
                    f'<tg-emoji emoji-id="5879883461711367869">⬇️</tg-emoji> К выплате: <b>{money(row["payout"])} USDT</b>\n'
                    f'<tg-emoji emoji-id="5796440171364749940">📌</tg-emoji> Статус: <b>Завершён</b>\n'
                    f'<tg-emoji emoji-id="6005570495603282482">🔑</tg-emoji> ID выплаты: <code>{escape(payout_id or "не указан")}</code>',
                )
            except Exception:
                pass
    except Exception as exc:
        logging.error("Payout failed for %s (%s)", exchange_id, type(exc).__name__)
        with db() as con:
            con.execute(
                "UPDATE exchanges SET status=?,updated_at=? WHERE id=? AND status=?",
                (
                    "payout_pending",
                    datetime.now(timezone.utc).isoformat(),
                    exchange_id,
                    "payout_processing",
                ),
            )
        await _notify(
            user_id,
            f"✅ Оплата подтверждена, но выплата временно не завершилась. "
            f"Заявка <code>{exchange_id}</code> передана администратору. Не оплачивайте повторно.",
        )
        for admin_id in config.ADMIN_IDS:
            try:
                await bot.send_message(
                    admin_id,
                    f"🚨 <b>ТРЕБУЕТСЯ РУЧНАЯ ПРОВЕРКА ВЫПЛАТЫ</b>\n"
                    f"Заявка: <code>{exchange_id}</code>\n"
                    f"Причина: <code>{type(exc).__name__}</code>",
                )
            except Exception:
                pass


def fee_summary():
    active = [d for d in wallets.DIRECTIONS if setting(f"enabled_{d}") == "1"] or list(wallets.DIRECTIONS)
    pairs = {d: fee_pair(d) for d in active}
    if len(set(pairs.values())) == 1:
        le, gt = next(iter(pairs.values()))
        return f"До 50 USDT включительно — <b>{le}%</b>\nСвыше 50 USDT — <b>{gt}%</b>"
    lines = ["<i>до 50 USDT / свыше 50 USDT</i>"]
    for d, (le, gt) in pairs.items():
        lines.append(f"{wallets.dir_tag(d)} — <b>{le}%</b> / <b>{gt}%</b>")
    return "\n".join(lines)
