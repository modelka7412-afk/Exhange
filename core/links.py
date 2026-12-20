"""Protect reusable invoice/check links at rest, including in local SQLite backups."""

import base64
import hmac
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken

import config


def _cipher():
    key = config.LINK_ENCRYPTION_KEY or base64.urlsafe_b64encode(
        hmac.digest(config.BOT_TOKEN.encode(), b"usdt-exchange/links/v1", "sha256")
    )
    return Fernet(key)


def check_key():
    _cipher()


def seal(url):
    if not isinstance(url, str) or len(url) > 4096 or any(c.isspace() for c in url):
        raise ValueError("Invalid provider link")
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError("Expected an HTTPS payment link")
    return _cipher().encrypt(url.encode()).decode()


def unseal(value):
    if not value:
        return None
    try:
        return _cipher().decrypt(value.encode()).decode()
    except InvalidToken:
        return None
