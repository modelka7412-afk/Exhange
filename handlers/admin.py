import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from core import wallets
from core.db import db, delete_setting, set_setting, setting
from core.loader import bot
from core.states import Forms
from core.utils import is_admin, money
from services.backup import build_project_archive
from services.exchange import fee_pair
from services.payments import (api_balance, cryptobot_create_invoice, cryptobot_invoice_paid,
                               lave_create_invoice, lave_invoice_paid, xrocket_create_invoice,
                               xrocket_invoice_paid)
from ui.keyboards import admin_keyboard, cancel_keyboard, make_button
from ui.screens import edit_saved_screen, edit_screen

router = Router(name='admin')


@router.callback_query(F.data == 'admin')
async def admin_panel(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id):
        return await call.answer('Нет доступа', show_alert=True)
    await state.clear()
    await edit_screen(call.message, '<b>⚙️ ПАНЕЛЬ АДМИНИСТРАТОРА</b>\n<i>━━━━━━━━━━━━━━━━━━━━</i>\n<blockquote>Управление комиссиями, лимитами, резервами, статистикой и рассылками.</blockquote>\nВыберите раздел ниже.', reply_markup=admin_keyboard())
    await call.answer()


@router.callback_query(F.data == 'adm_export')
async def admin_export(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return await call.answer('Нет доступа', show_alert=True)
    await call.answer('Собираю архив…')
    try:
        archive, filename = await asyncio.to_thread(build_project_archive)
        await bot.send_document(
            call.from_user.id, BufferedInputFile(archive, filename=filename),
            caption='Архив проекта и базы данных',
        )
    except Exception:
        logging.exception('Не удалось собрать архив проекта')
        await call.message.answer('Не удалось собрать архив.')


def _fee_keys(fee_dir):
    if fee_dir == 'all':
        return 'fee_le_50', 'fee_gt_50'
    return f'fee_le_50_{fee_dir}', f'fee_gt_50_{fee_dir}'


@router.callback_query(F.data == 'adm_fees')
async def admin_fees(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id): return await call.answer('Нет доступа', show_alert=True)
    await state.clear()
    lines = [f'<tg-emoji emoji-id="5940601208216493909">🌐</tg-emoji> Общая (по умолчанию): <b>{setting("fee_le_50")}%</b> / <b>{setting("fee_gt_50")}%</b>']
    rows = [[InlineKeyboardButton(text='Общая (по умолчанию)', icon_custom_emoji_id = '5940601208216493909', callback_data='fee_set_all')]]
    for d in wallets.DIRECTIONS:
        le, gt = fee_pair(d)
        own = setting(f'fee_le_50_{d}') is not None or setting(f'fee_gt_50_{d}') is not None
        lines.append(f'{wallets.dir_tag(d)}: <b>{le}%</b> / <b>{gt}%</b>' + ('' if own else ' <i>(общая)</i>'))
        rows.append([make_button(text=wallets.dir_text(d), icon_custom_emoji_id=wallets.tg_id(d[0]), callback_data=f'fee_set_{d}')])
    rows.append([make_button(text='Назад', icon_custom_emoji_id='5877536313623711363', callback_data='admin')])
    await edit_screen(call.message, '<b>💸 КОМИССИИ ПО НАПРАВЛЕНИЯМ</b>\n<i>━━━━━━━━━━━━━━━━━━━━</i>\n<i>до 50 USDT включительно / свыше 50 USDT</i>\n\n' + '\n'.join(lines) + '\n\n<blockquote>Выберите направление, чтобы изменить его комиссию. Направления без своей комиссии используют общую.</blockquote>', InlineKeyboardMarkup(inline_keyboard=rows))
    await call.answer()


@router.callback_query(F.data.regexp(r'^fee_set_(all|[a-z]2[a-z])$'))
async def fee_set(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id): return await call.answer('Нет доступа', show_alert=True)
    fee_dir = call.data.removeprefix('fee_set_')
    if fee_dir != 'all' and not wallets.valid_direction(fee_dir):
        return await call.answer('Неизвестное направление', show_alert=True)
    le, gt = (setting('fee_le_50'), setting('fee_gt_50')) if fee_dir == 'all' else fee_pair(fee_dir)
    title = 'Общая (по умолчанию)' if fee_dir == 'all' else wallets.dir_tag(fee_dir)
    await state.update_data(fee_dir=fee_dir, ui_chat_id=call.message.chat.id, ui_message_id=call.message.message_id)
    await state.set_state(Forms.fee_under)
    rows = []
    if fee_dir != 'all':
        rows.append([InlineKeyboardButton(text='↩️ Сбросить на общую', callback_data=f'fee_reset_{fee_dir}')])
    rows.append([make_button(text='Назад', icon_custom_emoji_id = '5877536313623711363', callback_data='adm_fees')])
    await edit_screen(call.message, f'<b>💸 КОМИССИЯ: {title}</b>\n<i>━━━━━━━━━━━━━━━━━━━━</i>\n\n├ До 50 USDT включительно: <b>{le}%</b>\n└ Свыше 50 USDT: <b>{gt}%</b>\n\n<blockquote>Введите новую комиссию для суммы до 50 USDT. Допустимый диапазон: 0–100%.</blockquote>', InlineKeyboardMarkup(inline_keyboard=rows))
    await call.answer()


@router.callback_query(F.data.regexp(r'^fee_reset_[a-z]2[a-z]$'))
async def fee_reset(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id): return await call.answer('Нет доступа', show_alert=True)
    fee_dir = call.data.removeprefix('fee_reset_')
    if not wallets.valid_direction(fee_dir):
        return await call.answer('Неизвестное направление', show_alert=True)
    for key in _fee_keys(fee_dir):
        delete_setting(key)
    await admin_fees(call, state)


@router.message(Forms.fee_under)
async def set_fee_under(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id): return await state.clear()
    try: value = Decimal(message.text.replace(',', '.'))
    except Exception: return await edit_saved_screen(state, 'Введите число, например 3', cancel_keyboard('adm_fees'))
    if not value.is_finite() or value < 0 or value > 100: return await edit_saved_screen(state, 'Комиссия должна быть от 0 до 100%.', cancel_keyboard('adm_fees'))
    await state.update_data(fee_le_new=str(value))
    await state.set_state(Forms.fee_over)
    await edit_saved_screen(state, '💸 <b>ВТОРОЙ ТАРИФ</b>\n\nВведите новую комиссию для суммы свыше 50 USDT. Допустимый диапазон: 0–100%.', cancel_keyboard('adm_fees'))


@router.message(Forms.fee_over)
async def set_fee_over(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id): return await state.clear()
    try: value = Decimal(message.text.replace(',', '.'))
    except Exception: return await edit_saved_screen(state, 'Введите число, например 2', cancel_keyboard('adm_fees'))
    if not value.is_finite() or value < 0 or value > 100: return await edit_saved_screen(state, 'Комиссия должна быть от 0 до 100%.', cancel_keyboard('adm_fees'))
    data = await state.get_data()
    fee_dir = data.get('fee_dir', 'all')
    le_new = data.get('fee_le_new')
    if le_new is None:
        await state.clear()
        return await message.answer('Сессия устарела. Откройте «Комиссии» заново.')
    key_le, key_gt = _fee_keys(fee_dir)
    set_setting(key_le, le_new)
    set_setting(key_gt, value)
    title = 'Общая (по умолчанию)' if fee_dir == 'all' else wallets.dir_tag(fee_dir)
    await edit_saved_screen(state, f'✅ <b>КОМИССИИ ОБНОВЛЕНЫ</b>\n<i>{title}</i>\n\n├ До 50 USDT: <b>{le_new}%</b>\n└ Свыше 50 USDT: <b>{value}%</b>', admin_keyboard())
    await state.clear()


@router.callback_query(F.data == 'adm_limits')
async def admin_limits(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id): return await call.answer('Нет доступа', show_alert=True)
    await state.update_data(ui_chat_id=call.message.chat.id, ui_message_id=call.message.message_id)
    await edit_screen(call.message, f'<b>📏 ЛИМИТЫ ОБМЕНА</b>\n<i>━━━━━━━━━━━━━━━━━━━━</i>\n\n├ Минимальная сумма: <b>{setting("min_amount")} USDT</b>\n└ Максимальная сумма: <b>{setting("max_amount")} USDT</b>\n\nВведите новый минимальный лимит в USDT.', cancel_keyboard('admin'))
    await state.set_state(Forms.min_limit)
    await call.answer()


@router.message(Forms.min_limit)
async def set_min_limit(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id): return await state.clear()
    try: value = Decimal(message.text.replace(',', '.'))
    except Exception: return await edit_saved_screen(state, 'Введите корректное число.', cancel_keyboard('admin'))
    if not value.is_finite() or value <= 0 or value >= Decimal(setting('max_amount')): return await edit_saved_screen(state, 'Минимум должен быть больше нуля и меньше максимума.', cancel_keyboard('admin'))
    set_setting('min_amount', value)
    await state.set_state(Forms.max_limit)
    await edit_saved_screen(state, 'Введите новый максимальный лимит:', cancel_keyboard('admin'))


@router.message(Forms.max_limit)
async def set_max_limit(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id): return await state.clear()
    try: value = Decimal(message.text.replace(',', '.'))
    except Exception: return await edit_saved_screen(state, 'Введите корректное число.', cancel_keyboard('admin'))
    if not value.is_finite() or value <= Decimal(setting('min_amount')) or value >= Decimal('1000000000'): return await edit_saved_screen(state, 'Максимум должен быть больше минимума.', cancel_keyboard('admin'))
    set_setting('max_amount', value)
    await edit_saved_screen(state, f'✅ Лимиты обновлены: {setting("min_amount")}–{setting("max_amount")} USDT.', admin_keyboard())
    await state.clear()


async def _treasury_balances():
    lines, values = [], {}
    for code in wallets.CODES:
        values[code] = await api_balance(wallets.key(code))
        lines.append(f'{wallets.named(code)}: <b>{money(values[code])} USDT</b>')
    return lines


@router.callback_query(F.data == 'adm_treasury')
async def admin_treasury(call: CallbackQuery):
    if not is_admin(call.from_user.id): return await call.answer('Нет доступа', show_alert=True)
    try:
        lines = await _treasury_balances()
        text = ('<b>🏦 КАЗНА ОБМЕННИКА — API-БАЛАНСЫ</b>\n\n' + '\n'.join(lines) + '\n\n'
                '<i>Показаны реальные доступные балансы по API. Максимум обмена ограничивается балансом сервиса выплаты и общим лимитом в настройках.</i>')
    except Exception as exc:
        text = f'<b>🏦 КАЗНА ОБМЕННИКА</b>\n\n⚠️ Не удалось получить балансы по API: <code>{escape(str(exc)[:300])}</code>'
    rows = [[make_button(text=f'Пополнить через {wallets.name(code)}', icon_custom_emoji_id=wallets.tg_id(code), callback_data=f'treasury_{wallets.key(code)}')] for code in wallets.CODES]
    rows.append([InlineKeyboardButton(text='🔄 Обновить API-балансы', callback_data='real_balances')])
    rows.append([make_button(text='Назад', icon_custom_emoji_id='5877536313623711363', callback_data='admin')])
    await edit_screen(call.message, text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    await call.answer()


@router.callback_query(F.data.in_({f'treasury_{k}' for k in wallets.KEYS}))
async def treasury_select(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id): return await call.answer('Нет доступа', show_alert=True)
    currency = call.data.replace('treasury_', '')
    await state.update_data(treasury_currency=currency, ui_chat_id=call.message.chat.id, ui_message_id=call.message.message_id)
    await state.set_state(Forms.treasury_amount)
    service = wallets.name(wallets.CODE_BY_KEY[currency])
    note = '\n\n<i>Для Laveshka — максимум два знака после запятой (от 0.10 до 10 000 USDT).</i>' if currency == 'lave' else ''
    await edit_screen(call.message, f'<b>➕ ПОПОЛНЕНИЕ КАЗНЫ ЧЕРЕЗ {service.upper()}</b>\n\nВведите сумму пополнения в USDT. Бот создаст платёжный счёт, а казна обновится автоматически после проверки оплаты.{note}', cancel_keyboard('adm_treasury'))
    await call.answer()


@router.message(Forms.treasury_amount)
async def treasury_amount(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id): return await state.clear()
    try:
        amount = Decimal(message.text.replace(',', '.').strip())
        if not amount.is_finite() or amount <= 0 or amount > Decimal('1000000'):
            raise InvalidOperation
    except (InvalidOperation, ValueError, AttributeError):
        return await edit_saved_screen(state, 'Введите корректную сумму больше нуля (максимум 1 000 000 USDT).', cancel_keyboard('adm_treasury'))

    data = await state.get_data()
    currency = data['treasury_currency']
    deposit_id = uuid.uuid4().hex[:16]
    if currency == 'lave' and (amount != amount.quantize(Decimal('0.01')) or amount < Decimal('0.10') or amount > Decimal('10000')):
        return await edit_saved_screen(state, 'Для Laveshka сумма — от 0.10 до 10 000 USDT, максимум два знака после запятой.', cancel_keyboard('adm_treasury'))
    try:
        if currency == 'lave':
            invoice = await lave_create_invoice(amount, f'TREASURY-{deposit_id}', 'Пополнение казны')
            invoice_id = str(invoice['id'])
            pay_url = invoice.get('pay_url')
        elif currency == 'cryptobot':
            invoice = await cryptobot_create_invoice(amount, f'TREASURY-{deposit_id}')
            invoice_id = str(invoice['invoice_id'])
            pay_url = invoice.get('bot_invoice_url') or invoice.get('pay_url') or invoice.get('mini_app_invoice_url')
        else:
            invoice = await xrocket_create_invoice(amount, f'TREASURY-{deposit_id}', message.from_user)
            invoice_id = str(invoice.get('id') or invoice.get('invoiceId') or '')
            links = invoice.get('links') or {}
            pay_url = links.get('telegramBotLink') or links.get('webLink') or links.get('payLink')
        if not invoice_id or not pay_url:
            raise RuntimeError(f'Платёжный сервис не вернул ID счёта или ссылку: {str(invoice)[:300]}')
        with db() as con:
            con.execute('INSERT INTO treasury_deposits(id,user_id,currency,amount,invoice_id,pay_url,status,created_at) VALUES(?,?,?,?,?,?,?,?)',
                        (deposit_id, message.from_user.id, currency, float(amount), invoice_id, pay_url, 'pending', datetime.now(timezone.utc).isoformat()))
        service = wallets.name(wallets.CODE_BY_KEY[currency])
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text='💳 Оплатить счёт', url=pay_url)],
            [InlineKeyboardButton(text='🔎 Проверить оплату', callback_data=f'treasury_check_{deposit_id}')],
            [make_button(text='Назад', icon_custom_emoji_id='5877536313623711363', callback_data='adm_treasury')]
        ])
        await edit_saved_screen(state, f'<b>🧾 СЧЁТ НА ПОПОЛНЕНИЕ КАЗНЫ</b>\n<i>━━━━━━━━━━━━━━━━━━━━</i>\n\nСервис: <b>{service}</b>\nСумма: <b>{money(amount)} USDT</b>\nID платежа: <code>{deposit_id}</code>\n\nПосле оплаты нажмите «Проверить оплату». Казна пополнится только после подтверждения платёжным сервисом.', kb)
        await state.clear()
    except Exception as exc:
        logging.exception('Treasury invoice creation failed')
        await edit_saved_screen(state, f'⚠️ Не удалось создать счёт.\n<code>{escape(str(exc)[:350])}</code>', cancel_keyboard('adm_treasury'))
        await state.clear()


@router.callback_query(F.data.startswith('treasury_check_'))
async def treasury_check_payment(call: CallbackQuery):
    if not is_admin(call.from_user.id): return await call.answer('Нет доступа', show_alert=True)
    deposit_id = call.data.removeprefix('treasury_check_')
    with db() as con:
        row = con.execute('SELECT * FROM treasury_deposits WHERE id=?', (deposit_id,)).fetchone()
    if not row:
        return await call.answer('Счёт не найден.', show_alert=True)
    if row['status'] == 'paid':
        return await call.answer('Этот платёж уже зачислен.', show_alert=True)
    try:
        if row['currency'] == 'cryptobot':
            paid = await cryptobot_invoice_paid(row['invoice_id'])
        elif row['currency'] == 'lave':
            paid = await lave_invoice_paid(row['invoice_id'], order_id=f'TREASURY-{deposit_id}', amount=row['amount'])
        else:
            paid, _ = await xrocket_invoice_paid(invoice_id=row['invoice_id'])
        if not paid:
            return await call.answer('Оплата пока не подтверждена. Если оплатили только что, подождите и проверьте ещё раз.', show_alert=True)
        now = datetime.now(timezone.utc).isoformat()
        with db() as con:
            con.execute('BEGIN IMMEDIATE')
            update = con.execute("UPDATE treasury_deposits SET status='paid',paid_at=? WHERE id=? AND status='pending'", (now, deposit_id))
            if update.rowcount == 1:
                con.execute('UPDATE treasury SET balance=balance+? WHERE currency=?', (row['amount'], row['currency']))
                con.execute('INSERT INTO events(user_id,kind,amount,details,created_at) VALUES(?,?,?,?,?)',
                            (call.from_user.id, 'treasury_deposit_paid', row['amount'], f"{row['currency']} deposit {deposit_id}", now))
        if update.rowcount == 1:
            service = wallets.named(wallets.CODE_BY_KEY[row['currency']])
            await edit_screen(call.message, f'<b>✅ КАЗНА ПОПОЛНЕНА</b>\n\nСервис: <b>{service}</b>\nЗачислено: <b>+{money(row["amount"])} USDT</b>\nID платежа: <code>{deposit_id}</code>', InlineKeyboardMarkup(inline_keyboard=[[make_button(text='Назад к казне', icon_custom_emoji_id='5877536313623711363', callback_data='adm_treasury')]]))
            await call.answer('Оплата подтверждена и зачислена!')
        else:
            await call.answer('Этот платёж уже был обработан.', show_alert=True)
    except Exception:
        logging.exception('Treasury payment check failed')
        await call.answer('Не удалось проверить оплату. Попробуйте позже.', show_alert=True)


@router.callback_query(F.data == 'real_balances')
async def real_balances(call: CallbackQuery):
    if not is_admin(call.from_user.id): return await call.answer('Нет доступа', show_alert=True)
    try:
        lines = await _treasury_balances()
        await edit_screen(call.message, '<b>🔎 РЕАЛЬНЫЕ БАЛАНСЫ ПО API</b>\n<i>━━━━━━━━━━━━━━━━━━━━</i>\n\n' + '\n'.join(lines) + '\n\n<blockquote>Это реальные доступные балансы по API; лимит обмена рассчитывается по резерву сервиса выплаты.</blockquote>', cancel_keyboard('adm_treasury'))
    except Exception as exc:
        await edit_screen(call.message, f'Не удалось получить балансы: <code>{escape(str(exc)[:400])}</code>', cancel_keyboard('adm_treasury'))
    await call.answer()


@router.callback_query(F.data == 'adm_stats')
async def admin_stats(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return await call.answer('Нет доступа', show_alert=True)

    now = datetime.now(timezone.utc)
    week_start = (now - timedelta(days=7)).isoformat()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()

    with db() as con:
        users = con.execute('SELECT COUNT(*) n FROM users').fetchone()['n']
        total = con.execute('SELECT COUNT(*) n FROM exchanges').fetchone()['n']
        completed = con.execute("SELECT COUNT(*) n FROM exchanges WHERE status='completed'").fetchone()['n']
        pending = con.execute("SELECT COUNT(*) n FROM exchanges WHERE status IN ('awaiting_payment','waiting_payment','paid','payout_pending','payout_processing')").fetchone()['n']
        fees = con.execute("SELECT COALESCE(SUM(fee),0) v FROM exchanges WHERE status='completed'").fetchone()['v']
        by_dir = {d: con.execute("SELECT COUNT(*) n,COALESCE(SUM(amount),0) v FROM exchanges WHERE direction=? AND status='completed'", (d,)).fetchone() for d in wallets.DIRECTIONS}

        def period_stats(start=None):
            if start is None:
                row = con.execute("SELECT COUNT(*) n,COALESCE(SUM(amount),0) v,COALESCE(SUM(fee),0) f FROM exchanges WHERE status='completed'").fetchone()
            else:
                row = con.execute("SELECT COUNT(*) n,COALESCE(SUM(amount),0) v,COALESCE(SUM(fee),0) f FROM exchanges WHERE status='completed' AND updated_at>=?", (start,)).fetchone()
            return row

        all_time = period_stats()
        month = period_stats(month_start)
        week = period_stats(week_start)

    text = (
        '<b>📊 СТАТИСТИКА ОБМЕННИКА</b>\n'
        '<i>━━━━━━━━━━━━━━━━━━━━</i>\n\n'
        '<b>💰 ОБОРОТ</b>\n'
        f'├ За всё время: <b>{money(all_time["v"])} USDT</b> · {all_time["n"]} обменов\n'
        f'├ За месяц (с 1-го числа): <b>{money(month["v"])} USDT</b> · {month["n"]} обменов\n'
        f'└ За 7 дней: <b>{money(week["v"])} USDT</b> · {week["n"]} обменов\n\n'
        '<b>📈 ОБЩИЕ ПОКАЗАТЕЛИ</b>\n'
        f'├ Пользователей: <b>{users}</b>\n'
        f'├ Всего заявок: <b>{total}</b>\n'
        f'├ Успешно завершено: <b>{completed}</b>\n'
        f'├ В обработке: <b>{pending}</b>\n'
        f'└ Комиссии за всё время: <b>{money(fees)} USDT</b>\n\n'
        '<b>🔀 ПО НАПРАВЛЕНИЯМ (за всё время)</b>\n'
        + ''.join(f'{wallets.dir_tag(d)}: <b>{r["n"]}</b> обменов · {money(r["v"])} USDT\n' for d, r in by_dir.items()) + '\n'
        '<i>Периоды рассчитываются по времени завершения обмена (UTC); в оборот входят только завершённые обмены.</i>'
    )
    await edit_screen(call.message, text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text='🔄 Обновить', callback_data='adm_stats')],
        [make_button(text='⬅️ Назад', icon_custom_emoji_id='5877536313623711363', callback_data='admin')]
    ]))
    await call.answer()


@router.callback_query(F.data == 'adm_directions')
async def admin_directions(call: CallbackQuery):
    if not is_admin(call.from_user.id): return await call.answer('Нет доступа', show_alert=True)
    rows = []
    for d in wallets.DIRECTIONS:
        state_text = 'включено' if setting(f'enabled_{d}') == '1' else 'выключено'
        rows.append([make_button(text=f'{wallets.dir_text(d)}: {state_text}', icon_custom_emoji_id=wallets.tg_id(d[0]), callback_data=f'toggle_{d}')])
    rows.append([make_button(text='Назад', icon_custom_emoji_id='5877536313623711363', callback_data='admin')])
    await edit_screen(call.message, '<b>🔀 ДОСТУПНОСТЬ НАПРАВЛЕНИЙ</b>\n<i>━━━━━━━━━━━━━━━━━━━━</i>\n\nНажмите на направление, чтобы включить или выключить приём новых заявок.', reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    await call.answer()


@router.callback_query(F.data.regexp(r'^toggle_[a-z]2[a-z]$'))
async def toggle_direction(call: CallbackQuery):
    if not is_admin(call.from_user.id): return await call.answer('Нет доступа', show_alert=True)
    direction = call.data.removeprefix('toggle_')
    if not wallets.valid_direction(direction):
        return await call.answer('Неизвестное направление', show_alert=True)
    key = f'enabled_{direction}'
    set_setting(key, '0' if setting(key) == '1' else '1')
    await admin_directions(call)


@router.callback_query(F.data == 'adm_broadcast')
async def admin_broadcast(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id): return await call.answer('Нет доступа', show_alert=True)
    await state.set_state(Forms.broadcast)
    await state.update_data(ui_chat_id=call.message.chat.id, ui_message_id=call.message.message_id)
    await edit_screen(call.message, '<b>📣 РАССЫЛКА ПОЛЬЗОВАТЕЛЯМ</b>\n\nОтправьте текст рассылки следующим сообщением. Поддерживается HTML-разметка: <b>жирный</b>, <i>курсив</i>, <code>код</code> и <blockquote>цитаты</blockquote>.\n\n<i>Для отмены нажмите кнопку ниже.</i>', cancel_keyboard('admin'))
    await call.answer()


@router.message(Command('cancel'))
async def cancel_state(message: Message, state: FSMContext):
    await edit_saved_screen(state, '❌ Действие отменено.', InlineKeyboardMarkup(inline_keyboard=[[make_button(text='Главное меню', icon_custom_emoji_id='5877536313623711363', callback_data='home')]]))
    await state.clear()


@router.message(Forms.broadcast)
async def broadcast(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id): return await state.clear()
    with db() as con:
        users = [r['id'] for r in con.execute('SELECT id FROM users').fetchall()]
    sent = 0
    failed = 0
    for user_id in users:
        try:
            await bot.send_message(user_id, message.html_text or escape(message.text or ''))
            sent += 1
            await asyncio.sleep(0.04)
        except Exception:
            failed += 1
    await edit_saved_screen(state, f'<b>📣 РАССЫЛКА ЗАВЕРШЕНА</b>\n<i>━━━━━━━━━━━━━━━━━━━━</i>\n\n✅ Доставлено: <b>{sent}</b>\n⚠️ Ошибок: <b>{failed}</b>', admin_keyboard())
    await state.clear()
