from decimal import Decimal

import aiohttp

import config
from core.utils import money
from core.db import get_payment_token


async def request_json(method, url, headers=None, payload=None, params=None):
    timeout = aiohttp.ClientTimeout(total=25)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.request(
            method, url, headers=headers, json=payload, params=params, allow_redirects=False
        ) as response:
            data = await response.json(content_type=None)
            if response.status >= 300:
                raise RuntimeError(f"API HTTP {response.status}: {str(data)[:500]}")
            return data


async def cryptobot_create_invoice(amount, exchange_id):
    data = await request_json(
        "POST",
        f"{config.CRYPTOBOT_API_URL}/createInvoice",
        headers={"Crypto-Pay-API-Token": get_payment_token("cryptobot")},
        payload={
            "asset": "USDT",
            "amount": money(amount),
            "description": f"Обмен {exchange_id}",
            "expires_in": config.INVOICE_EXPIRE_SECONDS,
            "payload": exchange_id,
        },
    )
    if not data.get("ok"):
        raise RuntimeError(f"CryptoBot: {data}")
    return data["result"]


async def cryptobot_invoice_paid(invoice_id, *, order_id=None, amount=None):
    data = await request_json(
        "GET",
        f"{config.CRYPTOBOT_API_URL}/getInvoices",
        headers={"Crypto-Pay-API-Token": get_payment_token("cryptobot")},
        params={"invoice_ids": str(invoice_id)},
    )
    if not data.get("ok"):
        raise RuntimeError(f"CryptoBot: {data}")
    invoices = data.get("result", {}).get("items", [])
    for inv in invoices:
        if str(inv.get("invoice_id")) != str(invoice_id) or inv.get("status") != "paid":
            continue
        if order_id is not None and inv.get("payload") != order_id:
            return False
        if amount is not None and (
            inv.get("asset") != "USDT" or Decimal(str(inv.get("amount"))) != Decimal(str(amount))
        ):
            return False
        return True
    return False


async def cryptobot_balance():
    data = await request_json(
        "GET",
        f"{config.CRYPTOBOT_API_URL}/getBalance",
        headers={"Crypto-Pay-API-Token": get_payment_token("cryptobot")},
    )
    if not data.get("ok"):
        raise RuntimeError(f"CryptoBot: {data}")
    return sum(
        (
            Decimal(str(x.get("available", "0")))
            for x in data.get("result", [])
            if x.get("currency_code") == "USDT"
        ),
        Decimal("0"),
    )


async def cryptobot_transfer(user_id, amount, transfer_id):
    data = await request_json(
        "POST",
        f"{config.CRYPTOBOT_API_URL}/transfer",
        headers={"Crypto-Pay-API-Token": get_payment_token("cryptobot")},
        payload={
            "user_id": user_id,
            "asset": "USDT",
            "amount": money(amount),
            "spend_id": transfer_id,
            "comment": "USDT exchange payout",
            "disable_send_notification": False,
        },
    )
    if not data.get("ok"):
        raise RuntimeError(f"CryptoBot transfer: {data}")
    return data["result"]


async def cryptobot_create_check(amount, exchange_id):
    data = await request_json(
        "POST",
        f"{config.CRYPTOBOT_API_URL}/createCheck",
        headers={"Crypto-Pay-API-Token": get_payment_token("cryptobot")},
        payload={
            "asset": "USDT",
            "amount": money(amount),
        },
    )
    if not data.get("ok"):
        raise RuntimeError(f"CryptoBot createCheck: {data}")
    result = data.get("result") or {}
    link = result.get("bot_check_url")
    if not link:
        raise RuntimeError(f"CryptoBot не вернул ссылку на чек: {data}")
    return link, result


async def xrocket_create_invoice(amount, exchange_id, user):
    data = await request_json(
        "POST",
        f"{config.XROCKET_API_URL}/invoices",
        headers={"Authorization": f"Bearer {get_payment_token('xrocket')}", "Accept": "application/json"},
        payload={
            "priceAmount": money(amount),
            "priceCurrency": "USDT",
            "payoutCurrency": "USDT",
            "payCurrencies": ["USDT"],
            "clientInvoiceId": exchange_id,
            "description": f"Обмен {exchange_id}",
            "expiresIn": config.INVOICE_EXPIRE_SECONDS * 1000,
            "customer": {"telegramId": str(user.id), "telegramUsername": user.username or ""},
        },
    )
    return data


async def xrocket_invoice_paid(invoice_id=None, client_id=None):
    params = {"invoiceId": invoice_id} if invoice_id else {"clientInvoiceId": client_id}
    data = await request_json(
        "GET",
        f"{config.XROCKET_API_URL}/invoice",
        headers={"Authorization": f"Bearer {get_payment_token('xrocket')}"},
        params=params,
    )
    matched = not invoice_id or str(data.get("id") or data.get("invoiceId")) == str(invoice_id)
    return matched and data.get("status") == "paid", data


async def xrocket_balance():
    data = await request_json(
        "GET",
        f"{config.XROCKET_API_URL}/balances",
        headers={"Authorization": f"Bearer {get_payment_token('xrocket')}"},
    )
    items = data if isinstance(data, list) else data.get("balances", data.get("items", []))
    for item in items:
        if item.get("currency") == "USDT" or item.get("asset") == "USDT":
            return Decimal(str(item.get("available", item.get("balance", "0"))))
    return Decimal("0")


async def xrocket_cheque(amount, exchange_id):
    data = await request_json(
        "POST",
        f"{config.XROCKET_API_URL}/cheques",
        headers={"Authorization": f"Bearer {get_payment_token('xrocket')}", "Accept": "application/json"},
        payload={
            "clientChequeId": exchange_id,
            "asset": "USDT",
            "amount": money(amount),
            "description": f"Обмен USDT {exchange_id}",
        },
    )
    link = data.get("links", {}).get("telegramMiniAppLink")
    if not link:
        raise RuntimeError(f"xRocket не вернул ссылку на чек: {data}")
    return link, data


LAVE_API_URL = config.LAVE_API_URL


async def lave_request(method, path, payload=None, params=None):
    api_key = str(get_payment_token("lave") or "").strip()
    if not api_key or api_key.startswith("ВСТАВЬ_"):
        raise RuntimeError("Не указан LAVE_API_KEY в файле config.py")
    data = await request_json(
        method,
        f"{LAVE_API_URL}{path}",
        headers={"X-Api-Key": api_key, "Accept": "application/json"},
        payload=payload,
        params=params,
    )
    if not isinstance(data, dict) or not data.get("ok"):
        raise RuntimeError(f"Lave Pay: {str(data)[:400]}")
    return data.get("data")


async def lave_create_invoice(amount, exchange_id, description=None):
    amount = Decimal(str(amount)).quantize(Decimal("0.01"))
    invoice = await lave_request(
        "POST",
        "/invoices",
        payload={
            "amount": f"{amount:f}",
            "currency": "USDT",
            "accept": ["USDT"],
            "description": description or f"Обмен {exchange_id}",
            "order_id": exchange_id,
            "ttl": int(config.INVOICE_EXPIRE_SECONDS),
        },
    )
    if not invoice.get("id") or not invoice.get("pay_url"):
        raise RuntimeError(f"Lave Pay не вернул ссылку на оплату: {str(invoice)[:300]}")
    return invoice


async def lave_invoice_paid(invoice_id, order_id=None, amount=None):
    inv = await lave_request("GET", f"/invoices/{invoice_id}")
    if (
        inv.get("status") != "paid"
        or str(inv.get("id")) != str(invoice_id)
        or inv.get("currency", "USDT") != "USDT"
    ):
        return False
    if order_id is not None and inv.get("order_id") != order_id:
        return False
    if amount is not None:
        face = inv.get("face_amount") or inv.get("amount")
        if face is None or Decimal(str(face)) != Decimal(str(amount)).quantize(Decimal("0.01")):
            return False
    return True


async def lave_balance():
    me = await lave_request("GET", "/me")
    balances = me.get("balances") or {}
    return Decimal(str(balances.get("USDT", balances.get("USD", me.get("balance", "0")))))


async def lave_create_cheque(amount, exchange_id):
    cheque = await lave_request(
        "POST",
        "/cheques",
        payload={
            "amount": money(amount),
            "asset": "USDT",
            "activations": 1,
            "comment": f"Обмен USDT {exchange_id}",
            "idempotency_key": exchange_id,
        },
    )
    link = cheque.get("url")
    if not link:
        raise RuntimeError(f"Lave Pay не вернул ссылку на чек: {str(cheque)[:300]}")
    return link, cheque


async def api_balance(currency):
    if currency == "cryptobot":
        return await cryptobot_balance()
    if currency == "xrocket":
        return await xrocket_balance()
    if currency == "lave":
        return await lave_balance()
    raise ValueError(f"Неизвестный сервис: {currency}")
