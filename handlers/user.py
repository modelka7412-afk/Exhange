import logging
from html import escape

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from core.db import db, setting, user_record
from core import wallets
from core.links import unseal
from core.states import Forms
from core.utils import is_admin, money
from services import orders
from services.exchange import max_exchange_for_balance
from services.payments import api_balance
from ui.keyboards import admin_keyboard, cancel_keyboard, make_button
from ui.screens import edit_saved_screen, edit_screen, send_home

router = Router(name="user")


@router.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    user_record(message.from_user)
    await send_home(message, message.from_user)


@router.message(Command("admin"))
async def admin_command(message: Message):
    if not is_admin(message.from_user.id):
        return await message.answer("⛔ Нет доступа.")
    await message.answer("<b>⚙️ Панель администратора</b>", reply_markup=admin_keyboard())


@router.callback_query(F.data == "home")
async def home_callback(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await call.answer()
    await send_home(call.message, call.from_user)


@router.callback_query(F.data == "reserves")
async def reserves(call: CallbackQuery):
    try:
        blocks = []
        for code in wallets.CODES:
            balance = await api_balance(wallets.key(code))
            blocks.append(
                f"{wallets.tag(code)} <b>{wallets.name(code)}</b>\n<blockquote>Доступно по API: <b>{money(balance)} USDT</b></blockquote>\n"
            )
        text = (
            '<b><tg-emoji emoji-id="5877597667231534929">🗒</tg-emoji> РЕЗЕРВЫ ОБМЕННИКА</b>\n<i>━━━━━━━━━━━━━━━━━</i>\n\n'
            + "".join(blocks)
            + "\n<i>Баланс запрашивается напрямую у платёжных сервисов.</i>"
        )
    except Exception:
        logging.warning("Could not fetch public API balances")
        text = "⚠️ Не удалось получить резервы. Повторите запрос позже."
    await edit_screen(
        call.message,
        text,
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    make_button(
                        text="Назад", icon_custom_emoji_id="5877536313623711363", callback_data="home"
                    )
                ]
            ]
        ),
    )
    await call.answer()


def _enabled(direction):
    return setting(f"enabled_{direction}") == "1"


@router.callback_query(F.data == "exchange")
async def exchange_menu(call: CallbackQuery):
    rows = []
    for code in wallets.CODES:
        if any(_enabled(d) for d in wallets.DIRECTIONS if d[0] == code):
            rows.append(
                [
                    make_button(
                        text=wallets.name(code),
                        icon_custom_emoji_id=wallets.tg_id(code),
                        callback_data=f"src_{code}",
                    )
                ]
            )
    rows.append(
        [make_button(text="Назад", icon_custom_emoji_id="5877536313623711363", callback_data="home")]
    )
    await edit_screen(
        call.message,
        '<b><tg-emoji emoji-id="6005843436479975944">🔁</tg-emoji> ЧТО ВЫ ХОТИТЕ ОБМЕНЯТЬ?</b>\n<i>━━━━━━━━━━━━━━</i>\n\n<blockquote>Выберите, откуда вы отправляете USDT.</blockquote>\n<tg-emoji emoji-id="5776219138917668486">📈</tg-emoji> Комиссия рассчитывается автоматически и показывается до оплаты.\n\n<i>Нажмите на нужный сервис ниже.</i>',
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )
    await call.answer()


@router.callback_query(F.data.regexp(r"^src_[a-z]$"))
async def exchange_destination(call: CallbackQuery, state: FSMContext):
    await state.clear()
    src = call.data[4:]
    if src not in wallets.WALLETS:
        return await call.answer("Неизвестное направление", show_alert=True)
    rows = []
    for dst in wallets.CODES:
        direction = f"{src}2{dst}"
        if dst != src and _enabled(direction):
            rows.append(
                [
                    make_button(
                        text=wallets.name(dst),
                        icon_custom_emoji_id=wallets.tg_id(dst),
                        callback_data=f"dir_{direction}",
                    )
                ]
            )
    if not rows:
        return await call.answer("Это направление временно недоступно.", show_alert=True)
    rows.append(
        [make_button(text="Назад", icon_custom_emoji_id="5877536313623711363", callback_data="exchange")]
    )
    await edit_screen(
        call.message,
        f'<b><tg-emoji emoji-id="6005843436479975944">🔁</tg-emoji> КУДА ПЕРЕВЕСТИ?</b>\n<i>━━━━━━━━━━━━━━</i>\n\n<blockquote>Вы отправляете из: <b>{wallets.tag(src)} {wallets.name(src)}</b>\nВыберите, куда получить USDT.</blockquote>\n<i>Нажмите на нужный сервис ниже.</i>',
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )
    await call.answer()


@router.callback_query(F.data.regexp(r"^dir_[a-z]2[a-z]$"))
async def choose_direction(call: CallbackQuery, state: FSMContext):
    direction = call.data[4:]
    if not wallets.valid_direction(direction) or not _enabled(direction):
        return await call.answer("Это направление временно недоступно.", show_alert=True)
    src, dst = wallets.split(direction)
    await state.update_data(
        direction=direction, ui_chat_id=call.message.chat.id, ui_message_id=call.message.message_id
    )
    await state.set_state(Forms.amount)
    try:
        balance = await api_balance(wallets.key(dst))
        max_amount = max_exchange_for_balance(balance, direction)
        limit_text = f"Максимум обмена: <b>{money(max_amount)} USDT</b>"
    except Exception:
        logging.exception("Failed to fetch destination reserve")
        limit_text = f"Максимум обмена: <b>{setting('max_amount')} USDT</b>"
    minimum, _ = orders.limits(direction)
    note = (
        "\n\n<i>Для Laveshka сумма указывается максимум с двумя знаками после запятой.</i>"
        if src == "l"
        else ""
    )
    await edit_screen(
        call.message,
        f'<b><tg-emoji emoji-id="5875019892284985369">➕</tg-emoji> УКАЖИТЕ СУММУ ОБМЕНА</b>\n<i>━━━━━━━━━━━━━━</i>\n\n<blockquote>{wallets.tag(src)} {wallets.name(src)} → {wallets.tag(dst)} {wallets.name(dst)}</blockquote>\nОтправьте сумму в USDT одним сообщением.\n\n├ Минимум: <b>{money(minimum)} USDT</b>\n└ {limit_text}{note}',
        cancel_keyboard(f"src_{src}"),
    )
    await call.answer()


@router.message(Forms.amount)
async def amount_entered(message: Message, state: FSMContext):
    data = await state.get_data()
    direction = data.get("direction")
    if not wallets.valid_direction(direction or ""):
        await state.clear()
        return await message.answer("Сессия устарела. Нажмите /start и выберите направление заново.")
    src, dst = wallets.split(direction)
    back = f"src_{src}"
    try:
        row = await orders.create_draft(message.from_user.id, direction, message.text)
    except orders.OrderError as exc:
        return await edit_saved_screen(state, escape(str(exc)), cancel_keyboard(back))
    exchange_id = row["id"]
    amount, payout, fee = row["amount"], row["payout"], row["fee"]
    service_fee, check_fee = row["service_fee"], row["check_fee"]
    ui_data = await state.get_data()
    await state.clear()
    await state.update_data(
        exchange_id=exchange_id,
        ui_chat_id=ui_data.get("ui_chat_id"),
        ui_message_id=ui_data.get("ui_message_id"),
    )
    buttons = [
        [
            make_button(
                text="Создать счёт",
                icon_custom_emoji_id="5775937998948404844",
                callback_data=f"pay_{exchange_id}",
            )
        ],
        [make_button(text="Назад", icon_custom_emoji_id="5877536313623711363", callback_data=back)],
    ]
    source = wallets.named(src)
    dest = wallets.named(dst)
    fee_lines = f"├ Комиссия сервиса: <b>{money(service_fee)} USDT ({money(row['rate'])}%)</b>"
    if check_fee != "0":
        fee_lines += f"\n├ Комиссия за чек CryptoBot: <b>{money(check_fee)} USDT (3%)</b>"
    fee_lines += f"\n└ Всего комиссий: <b>{money(fee)} USDT</b>"
    await edit_saved_screen(
        state,
        f'<b><tg-emoji emoji-id="5877597667231534929">🗒</tg-emoji> ПРОВЕРЬТЕ УСЛОВИЯ ОБМЕНА</b>\n<i>━━━━━━━━━━━━━━</i>\n\n<tg-emoji emoji-id="5886707481844912001">↔️</tg-emoji> <b>Вы отправляете</b>\n<blockquote>{money(amount)} USDT · {source}</blockquote>\n<tg-emoji emoji-id="5843862283964390528">🔖</tg-emoji> <b>Комиссии</b>\n<blockquote>{fee_lines}</blockquote>\n<tg-emoji emoji-id="5886762118123886049">↔️</tg-emoji> <b>Вы получите</b>\n<blockquote><b>{money(payout)} USDT</b> · {dest}</blockquote>\n<tg-emoji emoji-id="5987802868734760945">🏷</tg-emoji> Номер заявки: <code>{exchange_id}</code>\n\n<i>После создания счёта оплатите его. Выплата будет запущена после подтверждения платежа.</i>',
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
    )


@router.callback_query(F.data.startswith("pay_"))
async def create_payment(call: CallbackQuery):
    exchange_id = call.data[4:]
    try:
        row = await orders.create_invoice(call.from_user, exchange_id)
        amount = row["amount"]
        link = unseal(row["payment_link"])
        if row["status"] == "invoice_creating":
            return await call.answer("Счёт уже создаётся.", show_alert=True)
        if row["status"] != "waiting_payment" or not link:
            return await call.answer("Заявка уже обработана. Проверьте историю обменов.", show_alert=True)
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [make_button(text="Оплатить счёт", icon_custom_emoji_id="5778318458802409852", url=link)],
                [
                    make_button(
                        text="Проверить оплату",
                        icon_custom_emoji_id="5985596818912712352",
                        callback_data=f"check_{exchange_id}",
                    )
                ],
                [
                    make_button(
                        text="Назад", icon_custom_emoji_id="5877536313623711363", callback_data="home"
                    )
                ],
            ]
        )
        await edit_screen(
            call.message,
            f'<b><tg-emoji emoji-id="5967432491684860012">🛜</tg-emoji> СЧЁТ ГОТОВ К ОПЛАТЕ</b>\n<i>━━━━━━━━━━━━━━</i>\n\nСумма счёта: <b>{money(amount)} USDT</b>\nНомер заявки: <code>{exchange_id}</code>\n\n<blockquote>① Нажмите «Оплатить счёт».\n② Завершите оплату в платёжном сервисе.\n③ Вернитесь сюда и нажмите «Проверить оплату».</blockquote>\n<i>Не оплачивайте один счёт повторно.</i>',
            reply_markup=kb,
        )
        await call.answer()
    except orders.OrderError as exc:
        await call.answer(str(exc), show_alert=True)


@router.callback_query(F.data.startswith("check_"))
async def check_payment(call: CallbackQuery):
    try:
        row = await orders.check_payment(call.from_user.id, call.data[6:])
    except orders.OrderError as exc:
        return await call.answer(str(exc), show_alert=True)
    messages = {
        "completed": "Оплата подтверждена! Чек доступен в чате или в истории Mini App.",
        "waiting_payment": "Оплата пока не найдена. Если вы уже оплатили, подождите немного.",
        "payout_pending": "Оплата подтверждена, выплата на проверке. Не платите повторно.",
        "payout_processing": "Выплата уже выполняется.",
        "cancelled": "Заявка отменена.",
    }
    await call.answer(messages.get(row["status"], "Проверьте статус заявки в истории."), show_alert=True)


@router.callback_query(F.data == "cancel_flow")
async def cancel_flow(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await call.answer("Действие отменено")
    await send_home(call.message, call.from_user)


@router.callback_query(F.data == "cancel_exchange")
async def cancel_exchange(call: CallbackQuery):
    with db() as con:
        row = con.execute(
            "SELECT id,status FROM exchanges WHERE user_id=? ORDER BY created_at DESC LIMIT 1",
            (call.from_user.id,),
        ).fetchone()
    if row:
        orders.cancel_order(call.from_user.id, row["id"])
    await call.answer("Заявка отменена. Если счёт уже оплачен, напишите в поддержку.", show_alert=True)
    await send_home(call.message, call.from_user)
