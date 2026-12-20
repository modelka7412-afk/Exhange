import hashlib
import os
from html import escape

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import FSInputFile, ReplyKeyboardRemove

import config
from core import wallets
from core.db import db, set_setting, setting
from core.loader import bot
from core.utils import money
from services.exchange import fee_summary
from ui.keyboards import main_keyboard


async def edit_screen(message, text, reply_markup=None):
    try:
        if message.photo or message.caption is not None:
            return await message.edit_caption(caption=text, reply_markup=reply_markup)
        return await message.edit_text(text=text, reply_markup=reply_markup)
    except TelegramBadRequest as exc:
        if 'message is not modified' in str(exc).lower():
            return None
        raise


async def edit_saved_screen(state, text, reply_markup=None):
    data = await state.get_data()
    chat_id = data.get('ui_chat_id')
    message_id = data.get('ui_message_id')
    if not chat_id or not message_id:
        return None
    try:
        return await bot.edit_message_caption(chat_id=chat_id, message_id=message_id, caption=text, reply_markup=reply_markup)
    except TelegramBadRequest as exc:
        if 'message is not modified' in str(exc).lower():
            return None
        try:
            return await bot.edit_message_text(chat_id=chat_id, message_id=message_id, text=text, reply_markup=reply_markup)
        except TelegramBadRequest as exc2:
            if 'message is not modified' in str(exc2).lower():
                return None
            raise


def _kb_key(user_id):
    return 'adminkb_' + hashlib.sha256(str(user_id).encode()).hexdigest()


async def hide_admin_keyboard(target, user_id):
    key = _kb_key(user_id)
    if setting(key) != '1':
        return
    set_setting(key, '0')
    notice = await target.answer('⌨️ Клавиатура скрыта', reply_markup=ReplyKeyboardRemove())
    await notice.delete()


async def send_home(target, user):
    await hide_admin_keyboard(target, user.id)
    with db() as con:
        count = con.execute("SELECT COUNT(*) n FROM exchanges WHERE user_id=? AND status='completed'", (user.id,)).fetchone()['n']
        volume = con.execute("SELECT COALESCE(ROUND(SUM(amount),6),0) v FROM exchanges WHERE user_id=? AND status='completed'", (user.id,)).fetchone()['v']
    text = ('<b><tg-emoji emoji-id="6005843436479975944">🔁</tg-emoji> USDT EXCHANGE</b>\n'
            '<i>━━━━━━━━━━━━━━</i>\n'
            '<blockquote>Мгновенный обмен USDT между '
            f'{wallets.tag("c")} <b>CryptoBot</b>, {wallets.tag("x")} <b>xRocket</b> и {wallets.tag("l")} <b>Laveshka</b>.</blockquote>\n\n'
            '<tg-emoji emoji-id="5879770735999717115">👤</tg-emoji> <b>ВАШ ПРОФИЛЬ</b>\n'
            f'├ Имя: <b>{escape(user.full_name)}</b>\n'
            f'├ Telegram ID: <code>{user.id}</code>\n'
            f'├ Успешных обменов: <b>{count}</b>\n'
            f'└ Общий оборот: <b>{money(volume)} USDT</b>\n\n'
            '<tg-emoji emoji-id="5776219138917668486">📈</tg-emoji> <b>КОМИССИЯ СЕРВИСА</b>\n'
            f'<blockquote>{fee_summary()}</blockquote>\n'
            '<tg-emoji emoji-id="5931409969613116639">🛡</tg-emoji> <i>Перед подтверждением вы увидите точную сумму комиссии и выплаты.</i>\n\n'
            '<b>Выберите действие в меню ниже.</b>')
    photo_path = config.PHOTO_PATH if config.PHOTO_PATH and os.path.isfile(config.PHOTO_PATH) else None
    if getattr(target.from_user, 'is_bot', False):
        return await edit_screen(target, text, main_keyboard(user.id, private=target.chat.type == 'private'))
    photo = FSInputFile(photo_path) if photo_path else None
    if photo:
        await target.answer_photo(photo, caption=text, reply_markup=main_keyboard(user.id, private=target.chat.type == 'private'))
    else:
        await target.answer(text, reply_markup=main_keyboard(user.id, private=target.chat.type == 'private'))
