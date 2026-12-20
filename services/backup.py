import os
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from io import BytesIO

import config

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {
    "__pycache__",
    ".git",
    ".idea",
    ".vscode",
    "venv",
    ".venv",
    "env",
    "node_modules",
    ".pytest_cache",
    ".ruff_cache",
    "demo",
}
SKIP_SUFFIXES = (".pyc", ".zip")
SKIP_FILES = {".env", "config.py", "config.py~"}


def snapshot_database(path):
    with tempfile.TemporaryDirectory() as folder:
        copy_path = os.path.join(folder, "snapshot.db")
        source = sqlite3.connect(path)
        target = sqlite3.connect(copy_path)
        try:
            source.backup(target)
            # Never include legacy secrets or bearer URLs in the downloadable copy.
            target.execute("PRAGMA secure_delete=ON")
            target.execute("DROP TABLE IF EXISTS payment_tokens")
            target.execute("UPDATE exchanges SET payment_link=NULL, receipt_link=NULL")
            target.execute("UPDATE treasury_deposits SET pay_url=''")
            target.commit()
            target.execute("VACUUM")
            dump = "\n".join(target.iterdump())
        finally:
            target.close()
            source.close()
        with open(copy_path, "rb") as file:
            return file.read(), dump


def build_project_archive():
    db_path = os.path.abspath(config.DATABASE_PATH)
    db_files = {db_path, db_path + "-wal", db_path + "-shm", db_path + "-journal"}
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for folder, dirs, files in os.walk(PROJECT_ROOT):
            dirs[:] = [name for name in dirs if name not in SKIP_DIRS]
            for name in files:
                full = os.path.abspath(os.path.join(folder, name))
                if (
                    os.path.islink(full)
                    or full in db_files
                    or name in SKIP_FILES
                    or name.startswith((".env.", "config.py.", ".config.py."))
                    or name.endswith(
                        SKIP_SUFFIXES
                        + (
                            ".db",
                            ".sqlite",
                            ".sqlite3",
                            ".pem",
                            ".key",
                            ".log",
                            ".sql",
                            ".bak",
                            "-wal",
                            "-shm",
                            "-journal",
                        )
                    )
                ):
                    continue
                archive.write(full, os.path.relpath(full, PROJECT_ROOT))
        if os.path.isfile(db_path):
            data, dump = snapshot_database(db_path)
            if db_path.startswith(PROJECT_ROOT + os.sep):
                arcname = os.path.relpath(db_path, PROJECT_ROOT)
            else:
                arcname = os.path.basename(db_path)
            archive.writestr(arcname, data)
            archive.writestr("dump.sql", dump)
    filename = f"project_{datetime.now():%Y%m%d_%H%M%S}.zip"
    return buffer.getvalue(), filename
