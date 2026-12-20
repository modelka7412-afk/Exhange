"""Validate the plain Python settings before starting either service."""

import re
from urllib.parse import urlsplit

import config


def validate_config():
    required = (
        "BOT_TOKEN",
        "SUPPORT_USERNAME",
        "CRYPTOBOT_TOKEN",
        "CRYPTOBOT_API_URL",
        "XROCKET_TOKEN",
        "XROCKET_API_URL",
        "LAVE_API_KEY",
        "LAVE_API_URL",
        "DATABASE_PATH",
    )
    missing = []
    for field in required:
        value = getattr(config, field)
        if not isinstance(value, str) or not value.strip() or value.strip().startswith("ВСТАВЬ_"):
            missing.append(field)
        else:
            setattr(config, field, value.strip())
    if not config.ADMIN_IDS:
        missing.append("ADMIN_IDS")
    if missing:
        raise RuntimeError("Заполните в config.py следующие поля: " + ", ".join(missing))
    if not isinstance(config.ADMIN_IDS, (list, tuple)) or any(
        type(uid) is not int or uid <= 0 for uid in config.ADMIN_IDS
    ):
        raise RuntimeError("В config.py укажите числовые ID, например ADMIN_IDS = [123456789]")
    if not re.fullmatch(r"[0-9]{1,10}:[A-Za-z0-9_-]{35}", config.BOT_TOKEN):
        raise RuntimeError("Проверьте формат BOT_TOKEN в config.py. Токен выдаёт @BotFather.")

    for field in ("CRYPTOBOT_API_URL", "XROCKET_API_URL", "LAVE_API_URL"):
        setattr(config, field, getattr(config, field).rstrip("/"))

    if config.MINI_APP_URL:
        config.MINI_APP_URL = config.MINI_APP_URL.strip()
        u = urlsplit(config.MINI_APP_URL)
        if (
            u.scheme != "https"
            or not u.hostname
            or u.username
            or u.password
            or u.query
            or u.fragment
            or u.path not in ("", "/")
        ):
            raise RuntimeError("В config.py укажите MINI_APP_URL вида https://exchange.example.org/")
        if (
            type(config.WEBAPP_PORT) is not int
            or not 1 <= config.WEBAPP_PORT <= 65535
            or type(config.WEBAPP_AUTH_TTL) is not int
            or config.WEBAPP_AUTH_TTL <= 0
        ):
            raise RuntimeError("Проверьте WEBAPP_PORT и WEBAPP_AUTH_TTL в config.py")
    if type(config.INVOICE_EXPIRE_SECONDS) is not int or config.INVOICE_EXPIRE_SECONDS <= 0:
        raise RuntimeError("В config.py задайте положительное целое INVOICE_EXPIRE_SECONDS")
