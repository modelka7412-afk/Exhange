"""One order lifecycle for aiogram callbacks and authenticated Mini App requests."""

import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING, ROUND_DOWN

import config
from core import wallets
from core.db import db, setting
from core.links import seal
from core.utils import money
from services import payments
from services.exchange import (
    CRYPTOBOT_CHECK_FEE_RATE,
    exchange_fees,
    fee_pair,
    fee_rate,
    max_exchange_for_balance,
    process_payout,
)


class OrderError(Exception):
    """Safe to display in the UI. Never forward provider responses to users."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def now():
    return datetime.now(timezone.utc)


def find_order(order_id, user_id):
    with db() as con:
        row = con.execute(
            "SELECT * FROM exchanges WHERE id=? AND user_id=?", (order_id, user_id)
        ).fetchone()
    if not row:
        raise OrderError("Заявка не найдена.", 404)
    return row


def limits(direction):
    minimum, maximum = Decimal(setting("min_amount")), Decimal(setting("max_amount"))
    precision = Decimal("0.000001")
    if direction[0] == "l":
        minimum = max(Decimal("0.10"), minimum)
        maximum = min(maximum, Decimal("10000"))
        precision = Decimal("0.01")
    return (
        minimum.quantize(precision, rounding=ROUND_CEILING),
        maximum.quantize(precision, rounding=ROUND_DOWN),
    )


def direction_info(direction):
    minimum, maximum = limits(direction)
    low, high = fee_pair(direction)
    return {
        "id": direction,
        "min": money(minimum),
        "max": money(maximum),
        "low": format(Decimal(low), "f"),
        "high": format(Decimal(high), "f"),
        "check": money(CRYPTOBOT_CHECK_FEE_RATE * 100) if direction[2] == "c" else "0",
    }


def validate(direction, value):
    if not wallets.valid_direction(direction) or setting(f"enabled_{direction}") != "1":
        raise OrderError("Направление недоступно. Выберите другое.", 409)
    text = value.strip().replace(",", ".") if isinstance(value, str) else ""
    if len(text) > 24 or not re.fullmatch(r"(?:[0-9]{1,9}(?:\.[0-9]*)?|\.[0-9]+)", text):
        raise OrderError("Введите сумму в USDT, например 12,50.")
    amount = Decimal(text)
    if not amount.is_finite() or amount <= 0:
        raise OrderError("Введите сумму больше нуля.")
    if direction[0] == "l" and amount != amount.quantize(Decimal("0.01")):
        raise OrderError("Для Laveshka укажите не больше двух знаков после запятой.")
    if amount != amount.quantize(Decimal("0.000001")):
        raise OrderError("Укажите не больше шести знаков после запятой.")
    minimum, maximum = limits(direction)
    if amount < minimum or amount > maximum:
        raise OrderError(f"Допустимая сумма от {money(minimum)} до {money(maximum)} USDT.")
    rate = fee_rate(amount, direction)
    service, check, total = exchange_fees(amount, direction, rate)
    if rate < 0 or total >= amount:
        raise OrderError("Сейчас для этой суммы нет доступного тарифа.", 409)
    return amount, rate, service, check, total


async def reserve(direction):
    dst = direction[2]
    try:
        balance = await payments.api_balance(wallets.key(dst))
        if not balance.is_finite() or balance < 0:
            raise ValueError("Invalid balance")
        return balance
    except Exception as exc:
        logging.warning("Reserve unavailable: %s (%s)", dst, type(exc).__name__)
        raise OrderError(
            f"Не удалось проверить резерв {wallets.name(dst)}. Попробуйте ещё раз.", 503
        ) from exc


def check_reserve(direction, amount, fee, balance):
    if amount - fee > balance:
        maximum = max_exchange_for_balance(balance, direction)
        if maximum < limits(direction)[0]:
            raise OrderError("В этом кошельке недостаточно средств для выплаты. Выберите другой.", 409)
        raise OrderError(f"С учётом резерва можно обменять до {money(maximum)} USDT.", 409)


async def create_draft(user_id, direction, value):
    validate(direction, value)
    balance = await reserve(direction)
    # Re-read settings after the await, so a changed tariff is shown before confirmation.
    amount, rate, service, check, total = validate(direction, value)
    check_reserve(direction, amount, total, balance)
    order_id = uuid.uuid4().hex[:20]
    stamp = now().isoformat()
    with db() as con:
        con.execute(
            """
            INSERT INTO exchanges(id,user_id,direction,amount,fee,payout,status,created_at,
                                  updated_at,service_fee,check_fee,rate)
            VALUES(?,?,?,?,?,?,'awaiting_payment',?,?,?,?,?)
        """,
            (
                order_id,
                user_id,
                direction,
                float(amount),
                float(total),
                float(amount - total),
                stamp,
                stamp,
                money(service),
                money(check),
                format(rate * 100, "f"),
            ),
        )
    return find_order(order_id, user_id)


async def _issue(src, amount, order_id, user):
    if src == "c":
        inv = await payments.cryptobot_create_invoice(amount, order_id)
        return inv["invoice_id"], inv.get("bot_invoice_url") or inv.get("pay_url") or inv.get(
            "mini_app_invoice_url"
        )
    if src == "x":
        inv = await payments.xrocket_create_invoice(amount, order_id, user)
        links = inv.get("links") or {}
        return (
            inv.get("id") or inv.get("invoiceId"),
            links.get("telegramBotLink") or links.get("webLink") or links.get("payLink"),
        )
    inv = await payments.lave_create_invoice(amount, order_id)
    return inv["id"], inv["pay_url"]


def invoice_expired(row):
    return bool(row["expires_at"] and datetime.fromisoformat(row["expires_at"]) <= now())


async def create_invoice(user, order_id):
    row = find_order(order_id, user.id)
    if row["status"] == "waiting_payment" and invoice_expired(row):
        raise OrderError("Время оплаты истекло. Если вы уже заплатили, проверьте платёж.", 409)
    if row["status"] in ("waiting_payment", "invoice_creating", "completed"):
        return row
    if row["status"] != "awaiting_payment":
        raise OrderError("Эта заявка уже обработана.", 409)
    direction = row["direction"]
    balance = await reserve(direction)
    amount, rate, service, check, total = validate(direction, money(row["amount"]))
    if (
        total != Decimal(str(row["fee"]))
        or amount - total != Decimal(str(row["payout"]))
        or (row["rate"] is not None and Decimal(row["rate"]) != rate * 100)
    ):
        raise OrderError("Тариф изменился. Вернитесь к обмену и проверьте новую сумму.", 409)
    check_reserve(direction, amount, total, balance)
    # Claim before network I/O. The chat and the web view may both be open.
    with db() as con:
        claimed = con.execute(
            """UPDATE exchanges SET status='invoice_creating', updated_at=?
            WHERE id=? AND user_id=? AND status='awaiting_payment' AND source_invoice IS NULL""",
            (now().isoformat(), order_id, user.id),
        )
    if claimed.rowcount != 1:
        return find_order(order_id, user.id)
    started = now()
    try:
        provider_id, url = await _issue(direction[0], amount, order_id, user)
        if not provider_id:
            raise ValueError("Missing invoice id")
        link = seal(url)
    except Exception as exc:
        # An ambiguous timeout must never auto-create another invoice for this order.
        logging.warning("Invoice unavailable: %s (%s)", order_id, type(exc).__name__)
        with db() as con:
            con.execute(
                """UPDATE exchanges SET status='invoice_failed', updated_at=?
                WHERE id=? AND status='invoice_creating'""",
                (now().isoformat(), order_id),
            )
        raise OrderError(
            "Счёт не создан. Если вы уже отправили деньги, обратитесь в поддержку.", 502
        ) from exc
    expires = (started + timedelta(seconds=config.INVOICE_EXPIRE_SECONDS)).isoformat()
    with db() as con:
        con.execute(
            """UPDATE exchanges SET status='waiting_payment', updated_at=?,
            source_invoice=?, payment_link=?, expires_at=? WHERE id=? AND status='invoice_creating'""",
            (now().isoformat(), str(provider_id), link, expires, order_id),
        )
    return find_order(order_id, user.id)


async def _paid(row):
    invoice_id, src = row["source_invoice"], row["direction"][0]
    if src == "c":
        return await payments.cryptobot_invoice_paid(invoice_id, order_id=row["id"], amount=row["amount"])
    if src == "x":
        paid, inv = await payments.xrocket_invoice_paid(invoice_id=invoice_id)
        return (
            paid
            and inv.get("clientInvoiceId") == row["id"]
            and inv.get("priceCurrency") == "USDT"
            and Decimal(str(inv["priceAmount"])) == Decimal(str(row["amount"]))
        )
    return await payments.lave_invoice_paid(invoice_id, order_id=row["id"], amount=row["amount"])


async def check_payment(user_id, order_id):
    row = find_order(order_id, user_id)
    if row["status"] in ("waiting_payment", "cancelled") and row["source_invoice"]:
        try:
            paid = await _paid(row)
        except Exception as exc:
            logging.warning("Payment verification unavailable: %s (%s)", order_id, type(exc).__name__)
            raise OrderError("Не удалось проверить оплату. Повторите проверку позже.", 502) from exc
        if not paid:
            return find_order(order_id, user_id)
        with db() as con:
            con.execute(
                """UPDATE exchanges SET status='paid', updated_at=?
                WHERE id=? AND user_id=? AND status IN ('waiting_payment','cancelled') AND source_invoice=?""",
                (now().isoformat(), order_id, user_id, row["source_invoice"]),
            )
    elif row["status"] != "paid":
        return row
    # process_payout atomically claims a paid order and never retries an uncertain payout.
    await process_payout(order_id, user_id)
    return find_order(order_id, user_id)


def cancel_order(user_id, order_id):
    find_order(order_id, user_id)
    with db() as con:
        con.execute(
            """UPDATE exchanges SET status='cancelled', updated_at=? WHERE id=?
            AND user_id=? AND status IN ('awaiting_payment','waiting_payment')""",
            (now().isoformat(), order_id, user_id),
        )
    return find_order(order_id, user_id)
