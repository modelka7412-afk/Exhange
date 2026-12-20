from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

import config
from core.utils import is_admin


BUTTON_ICON_FIELD_SUPPORTED = "icon_custom_emoji_id" in getattr(InlineKeyboardButton, "model_fields", {})


def make_button(text, *, icon_custom_emoji_id=None, **kwargs):
    if icon_custom_emoji_id and BUTTON_ICON_FIELD_SUPPORTED:
        return InlineKeyboardButton(
            text=text,
            icon_custom_emoji_id=str(icon_custom_emoji_id),
            **kwargs,
        )
    return InlineKeyboardButton(text=text, **kwargs)


def cancel_keyboard(back="home"):
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [make_button(text="Назад", icon_custom_emoji_id="5877536313623711363", callback_data=back)]
        ]
    )


def main_keyboard(user_id, *, private=True):
    rows = [
        [
            make_button(
                text="Обменять USDT", icon_custom_emoji_id="6143175355071995992", callback_data="exchange"
            )
        ],
        [
            make_button(
                text="Резервы", icon_custom_emoji_id="5877485980901971030", callback_data="reserves"
            ),
            make_button(
                text="Поддержка",
                icon_custom_emoji_id="6143000103226449637",
                url=f"https://t.me/{config.SUPPORT_USERNAME.lstrip('@')}",
            ),
        ],
    ]
    if is_admin(user_id):
        rows.append(
            [
                make_button(
                    text="Админ-панель", icon_custom_emoji_id="5877260593903177342", callback_data="admin"
                )
            ]
        )
    if private and config.MINI_APP_URL:
        rows.append([make_button(text="Открыть Mini App", web_app=WebAppInfo(url=config.MINI_APP_URL))])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                make_button(
                    text="Комиссии", icon_custom_emoji_id="5904451937364877708", callback_data="adm_fees"
                ),
                make_button(
                    text="Лимиты", icon_custom_emoji_id="5978588978473869034", callback_data="adm_limits"
                ),
            ],
            [
                make_button(
                    text="Казна", icon_custom_emoji_id="5909092713952714002", callback_data="adm_treasury"
                ),
                make_button(
                    text="Статистика", icon_custom_emoji_id="5909060785165836419", callback_data="adm_stats"
                ),
            ],
            [
                make_button(
                    text="Рассылка",
                    icon_custom_emoji_id="5924543850210139169",
                    callback_data="adm_broadcast",
                ),
                make_button(
                    text="Направления",
                    icon_custom_emoji_id="5924790939678678895",
                    callback_data="adm_directions",
                ),
            ],
            [make_button(text="Выгрузить БД", callback_data="adm_export")],
            [
                make_button(
                    text="Главное меню", icon_custom_emoji_id="5877536313623711363", callback_data="home"
                )
            ],
        ]
    )
