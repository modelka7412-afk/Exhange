import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

import config
from core.wallets import DIRECTIONS, KEYS


@contextmanager
def db():
    conn = sqlite3.connect(config.DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT, first_name TEXT, joined_at TEXT);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS exchanges(id TEXT PRIMARY KEY, user_id INTEGER, direction TEXT, amount REAL, fee REAL, payout REAL, source_invoice TEXT, payout_id TEXT, status TEXT, created_at TEXT, updated_at TEXT);
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, kind TEXT, amount REAL, details TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS treasury(currency TEXT PRIMARY KEY, balance REAL NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS webhook_ids(id TEXT PRIMARY KEY, created_at TEXT);
        CREATE TABLE IF NOT EXISTS admins(id_sha256 TEXT PRIMARY KEY, id_argon2 TEXT NOT NULL, added_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS treasury_deposits(id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, currency TEXT NOT NULL, amount REAL NOT NULL, invoice_id TEXT NOT NULL, pay_url TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL, paid_at TEXT);
        """)
        # Additive migration. Existing orders, fees and admin settings are preserved.
        columns = {r["name"] for r in con.execute("PRAGMA table_info(exchanges)")}
        for name in ("payment_link", "receipt_link", "service_fee", "check_fee", "rate", "expires_at"):
            if name not in columns:
                con.execute(f"ALTER TABLE exchanges ADD COLUMN {name} TEXT")
        con.execute(
            "CREATE INDEX IF NOT EXISTS idx_orders_by_user ON exchanges(user_id, created_at DESC, id DESC)"
        )
        defaults = {
            "fee_le_50": str(config.FEE_UNDER_OR_EQUAL_50),
            "fee_gt_50": str(config.FEE_OVER_50),
            "min_amount": str(config.MIN_EXCHANGE_AMOUNT),
            "max_amount": str(config.MAX_EXCHANGE_AMOUNT),
        }
        for direction in DIRECTIONS:
            defaults[f"enabled_{direction}"] = "1"
        for key, value in defaults.items():
            con.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (key, value))
        for currency in KEYS:
            con.execute("INSERT OR IGNORE INTO treasury(currency,balance) VALUES(?,0)", (currency,))


def setting(key):
    with db() as con:
        row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else None


def set_setting(key, value):
    with db() as con:
        con.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )


def delete_setting(key):
    with db() as con:
        con.execute("DELETE FROM settings WHERE key=?", (key,))


def user_record(user):
    with db() as con:
        con.execute(
            "INSERT INTO users(id,username,first_name,joined_at) VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET username=excluded.username, first_name=excluded.first_name",
            (user.id, user.username, user.first_name, datetime.now(timezone.utc).isoformat()),
        )


def get_payment_token(service):
    # Provider secrets stay out of new databases and exports.
    return {
        "cryptobot": config.CRYPTOBOT_TOKEN,
        "xrocket": config.XROCKET_TOKEN,
        "lave": config.LAVE_API_KEY,
    }[service]
