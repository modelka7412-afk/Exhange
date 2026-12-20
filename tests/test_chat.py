from unittest.mock import AsyncMock

from aiogram import Dispatcher
from aiogram.types import Update

from conftest import auth
from core.loader import bot
from handlers import setup_routers
from test_app import provider_mock


async def test_bot_and_mini_app_shared_order(monkeypatch, client):
    """Feed synthetic Telegram updates through the original dispatcher and FSM."""
    state = provider_mock(monkeypatch)
    dp = Dispatcher()
    setup_routers(dp)
    send = AsyncMock(return_value=True)
    monkeypatch.setattr(bot.session, "make_request", send)
    who = {"id": 12345, "is_bot": False, "first_name": "Иван", "username": "ivan"}
    chat = {"id": 12345, "type": "private"}
    seq = 0

    async def push(*, text=None, callback=None):
        nonlocal seq
        seq += 1
        update = {"update_id": seq}
        msg = {"message_id": 42, "date": 1700000000, "chat": chat, "from": who, "text": text or "exchange"}
        if callback:
            msg["from"] = {"id": 11111111, "is_bot": True, "first_name": "Test Bot"}
            update["callback_query"] = {
                "id": str(seq),
                "from": who,
                "message": msg,
                "chat_instance": "1",
                "data": callback,
            }
        else:
            update["message"] = msg
        send.reset_mock()
        await dp.feed_update(bot, Update.model_validate(update, context={"bot": bot}))
        return [call.args[1] for call in send.await_args_list]

    def buttons(messages):
        return [
            button
            for msg in messages
            if getattr(msg, "reply_markup", None)
            for row in msg.reply_markup.inline_keyboard
            for button in row
        ]

    home = buttons(await push(text="/start"))
    assert [x.text for x in home] == ["Обменять USDT", "Резервы", "Поддержка", "Открыть Mini App"]
    assert home[-1].web_app.url == "https://exchange.example.org/"
    assert [x.callback_data for x in buttons(await push(callback="exchange"))] == [
        "src_c",
        "src_x",
        "src_l",
        "home",
    ]
    assert "dir_c2l" in [x.callback_data for x in buttons(await push(callback="src_c"))]
    await push(callback="dir_c2l")
    create = buttons(await push(text="25,50"))[0]
    assert create.text == "Создать счёт"
    oid = create.callback_data[4:]
    headers = auth()
    url = "/api/orders/" + oid
    quote = await (await client.get(url, headers=headers)).json()
    assert quote["payout"] == "24.735"
    invoice = buttons(await push(callback=create.callback_data))
    assert [x.text for x in invoice] == ["Оплатить счёт", "Проверить оплату", "Назад"]
    data = await (await client.get(url, headers=headers)).json()
    assert invoice[0].url == data["pay_url"]
    state["paid"] = True
    await push(callback=invoice[1].callback_data)
    receipt = await (await client.get(url, headers=headers)).json()
    assert receipt["status"] == "completed" and receipt["receipt_url"]
    await push(callback=invoice[1].callback_data)
    assert state["checks"] == 1
    await dp.storage.close()
