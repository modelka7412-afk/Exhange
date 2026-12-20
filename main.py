import asyncio

from aiohttp import web

import config
from core.db import init_db
from core.links import check_key
from core.loader import bot, dp
from core.utils import sync_admins_from_config
from handlers import setup_routers
from webapp import create_app


async def main():
    check_key()
    init_db()
    sync_admins_from_config()
    setup_routers(dp)
    runner = None
    try:
        if config.MINI_APP_URL:
            runner = web.AppRunner(create_app(), access_log=None, shutdown_timeout=100)
            await runner.setup()
            await web.TCPSite(runner, config.WEBAPP_HOST, config.WEBAPP_PORT).start()
        await dp.start_polling(bot, close_bot_session=False)
    finally:
        if runner:
            await runner.cleanup()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
