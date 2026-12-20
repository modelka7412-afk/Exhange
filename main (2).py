#!/usr/bin/env python3
"""Запуск бота и Telegram Mini App одной командой: python main.py."""

import asyncio
import os
import re
import subprocess
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
REQUIREMENTS = ROOT / "requirements.txt"


def _dependencies_ready():
    # The project's requirements use lower and upper bounds, e.g. aiohttp>=3.12,<4.
    for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        spec = line.partition("#")[0].replace(" ", "").strip()
        if not spec:
            continue
        bounds = re.fullmatch(r"([\w.-]+)>=(\d+(?:\.\d+)*),<(\d+(?:\.\d+)*)", spec)
        if not bounds:
            return False
        name, low, high = bounds.groups()
        try:
            installed = metadata.version(name)
        except metadata.PackageNotFoundError:
            return False
        release = re.match(r"\d+(?:\.\d+)*", installed)
        if not release:
            return False
        lower, current, upper = (tuple(map(int, v.split("."))) for v in (low, release[0], high))
        if not lower <= current < upper:
            return False
    return True


def _prepare_python():
    # Keep the active Python if it's ready, otherwise use only the project's .venv.
    local = Path(sys.prefix).resolve() == VENV.resolve()
    if not local and (PYTHON.is_file() or not _dependencies_ready()):
        if not PYTHON.is_file():
            print("Первый запуск. Создаю локальное окружение .venv…", flush=True)
            subprocess.run([sys.executable, "-m", "venv", str(VENV)], check=True)
        if not (VENV / "pyvenv.cfg").is_file():
            raise RuntimeError("Проверьте окружение .venv в каталоге проекта.")
        args = [str(PYTHON), str(ROOT / "main.py"), *sys.argv[1:]]
        if os.name == "nt":
            raise SystemExit(subprocess.call(args))
        os.execv(str(PYTHON), args)

    if local and not _dependencies_ready():
        print("Устанавливаю зависимости в .venv…", flush=True)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "--no-input",
                "-r",
                str(REQUIREMENTS),
            ],
            check=True,
        )


def _web_address(config):
    # Railway forwards this domain to a manually selected Target Port.
    # A loopback listener is unreachable from the proxy outside the container.
    railway = any(
        os.environ.get(key)
        for key in (
            "RAILWAY_SERVICE_ID",
            "RAILWAY_PROJECT_ID",
            "RAILWAY_ENVIRONMENT_ID",
            "RAILWAY_DEPLOYMENT_ID",
            "RAILWAY_PUBLIC_DOMAIN",
            "RAILWAY_ENVIRONMENT",
        )
    )
    return ("0.0.0.0" if railway else config.WEBAPP_HOST), config.WEBAPP_PORT


async def main():
    from aiohttp import web

    import config
    from core.db import init_db
    from core.links import check_key
    from core.loader import bot, dp
    from core.utils import sync_admins_from_config
    from handlers import setup_routers
    from webapp import create_app

    runner = None
    try:
        check_key()
        app = create_app() if config.MINI_APP_URL else None
        host, port = _web_address(config)
        if "--check" in sys.argv[1:]:
            print(
                "Конфигурация и зависимости проверены. Mini App:",
                f"{host}:{port}" if app is not None else "отключён",
            )
            return
        init_db()
        sync_admins_from_config()
        setup_routers(dp)
        if app is not None:

            async def health(_request):
                return web.Response(text="ok", headers={"Cache-Control": "no-store"})

            app.router.add_get("/healthz", health)
            runner = web.AppRunner(app, access_log=None, shutdown_timeout=100)
            await runner.setup()
            await web.TCPSite(runner, host, port).start()
            print(f"Mini App запущен на {host}:{port}", flush=True)
        else:
            print("Mini App отключён. Чтобы включить, заполните MINI_APP_URL в config.py.", flush=True)
        print("Запускаю Telegram-бота… Для остановки нажмите Ctrl+C.", flush=True)
        await dp.start_polling(bot, close_bot_session=False)
    finally:
        if runner is not None:
            await runner.cleanup()
        await bot.session.close()


def launch():
    # Relative paths (SQLite, photo, assets) must work even when double-clicking
    # the file or launching it from a different working directory.
    os.chdir(ROOT)
    if sys.version_info < (3, 10):
        raise RuntimeError("Используйте Python 3.10 или новее. Рекомендуется Python 3.12.")
    for name in ("config.py", "core/config_check.py", "webapp.py", "requirements.txt"):
        if not (ROOT / name).is_file():
            raise RuntimeError(f"Рядом с main.py не найден {name}. Замените main.py в папке проекта.")
    from core.config_check import validate_config

    validate_config()
    _prepare_python()
    asyncio.run(main())


if __name__ == "__main__":
    try:
        launch()
    except KeyboardInterrupt:
        pass
    except (RuntimeError, OSError, ValueError, ImportError, subprocess.CalledProcessError) as exc:
        print(f"Ошибка запуска: {exc}", file=sys.stderr)
        if os.name == "nt" and sys.stdin.isatty():
            input("Нажмите Enter для выхода…")
        sys.exit(1)
