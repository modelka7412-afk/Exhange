import hashlib
import os
from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN

from cryptography.exceptions import InvalidKey
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

import config
from core.db import db


def money(value):
    return (
        f"{Decimal(str(value)).quantize(Decimal('0.000001'), rounding=ROUND_DOWN):f}".rstrip("0").rstrip(
            "."
        )
        or "0"
    )


_CACHE = {}
_CACHE_LIMIT = 10000


def _sha256(key):
    return hashlib.sha256(key).hexdigest()


def _argon2_hash(key):
    kdf = Argon2id(salt=os.urandom(16), length=32, iterations=3, lanes=4, memory_cost=65536)
    return kdf.derive_phc_encoded(key)


def sync_admins_from_config():
    wanted = {}
    for admin_id in config.ADMIN_IDS:
        key = str(admin_id).strip().encode()
        if key:
            wanted[_sha256(key)] = key
    now = datetime.now(timezone.utc).isoformat()
    with db() as con:
        con.execute("DELETE FROM settings WHERE key LIKE 'admin\\_kb\\_%' ESCAPE '\\'")
        stored = {r["id_sha256"] for r in con.execute("SELECT id_sha256 FROM admins")}
        for digest in stored - set(wanted):
            con.execute("DELETE FROM admins WHERE id_sha256=?", (digest,))
        for digest in set(wanted) - stored:
            con.execute(
                "INSERT INTO admins(id_sha256,id_argon2,added_at) VALUES(?,?,?)",
                (digest, _argon2_hash(wanted[digest]), now),
            )
    _CACHE.clear()


def _check_admin(key):
    digest = _sha256(key)
    with db() as con:
        row = con.execute("SELECT id_argon2 FROM admins WHERE id_sha256=?", (digest,)).fetchone()
    if row:
        try:
            Argon2id.verify_phc_encoded(key, row["id_argon2"])
            return True
        except InvalidKey:
            pass
    return False


def is_admin(user_id):
    if user_id not in config.ADMIN_IDS:
        return False
    if user_id in _CACHE:
        return _CACHE[user_id]
    result = _check_admin(str(user_id).encode())
    if len(_CACHE) >= _CACHE_LIMIT:
        _CACHE.clear()
    _CACHE[user_id] = result
    return result
