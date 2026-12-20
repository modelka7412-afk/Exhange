import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import urlencode
import hashlib
import hmac

import pytest

import config

# Replace all live settings in memory before importing any client or opening SQLite.
vars(config).update(
    BOT_TOKEN="11111111:" + "a" * 35,
    ADMIN_IDS=[71001],
    SUPPORT_USERNAME="@support_test",
    DATABASE_PATH=":memory:",
    MINI_APP_URL="https://exchange.example.org/",
    LINK_ENCRYPTION_KEY="",
    WEBAPP_AUTH_TTL=3600,
    WEBAPP_PORT=3000,
    WEBAPP_HOST="127.0.0.1",
    PHOTO_PATH="",
    INVOICE_EXPIRE_SECONDS=3600,
    CRYPTOBOT_TOKEN="SECRET-C",
    CRYPTOBOT_API_URL="https://c.invalid",
    XROCKET_TOKEN="SECRET-X",
    XROCKET_API_URL="https://x.invalid",
    LAVE_API_KEY="SECRET-L",
    LAVE_API_URL="https://l.invalid",
    FEE_UNDER_OR_EQUAL_50="3",
    FEE_OVER_50="2",
    MIN_EXCHANGE_AMOUNT="1",
    MAX_EXCHANGE_AMOUNT="1000",
)

from core.db import init_db
from core.loader import bot
from services import payments
from webapp import create_app


def auth(uid=12345, age=0, user=True):
    fields = {"auth_date": int(time.time()) - age, "query_id": "test-query"}
    if user:
        fields["user"] = json.dumps(
            {"id": uid, "first_name": "Иван", "last_name": "Тестов", "username": "ivan"}
        )
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    key = hmac.digest(b"WebAppData", config.BOT_TOKEN.encode(), hashlib.sha256)
    fields["hash"] = hmac.digest(key, check.encode(), hashlib.sha256).hex()
    return {"Authorization": "tma " + urlencode(fields)}


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATABASE_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(bot, "send_message", AsyncMock())
    monkeypatch.setattr(
        payments, "request_json", AsyncMock(side_effect=AssertionError("Unexpected provider call"))
    )
    init_db()


@pytest.fixture
async def client(aiohttp_client):
    return await aiohttp_client(create_app())


@pytest.fixture
def user():
    return SimpleNamespace(id=12345, username="ivan", first_name="Иван")
