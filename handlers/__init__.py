from aiogram import Dispatcher

from . import admin, user


def setup_routers(dp: Dispatcher) -> None:
    dp.include_router(user.router)
    dp.include_router(admin.router)
