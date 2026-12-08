from __future__ import annotations

import os
from pathlib import Path
from threading import Lock

from pymongo import MongoClient
from pymongo.database import Database

_client: MongoClient | None = None
_lock = Lock()
_env_loaded = False

_PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_env_file(env_path: Path | None = None) -> None:
    """Load key=value pairs from a local .env file without overriding OS variables."""
    global _env_loaded
    if _env_loaded and env_path is None:
        return

    target = env_path or (_PROJECT_ROOT / ".env")
    if env_path is None:
        _env_loaded = True

    if not target.is_file():
        return

    for raw_line in target.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


load_env_file()


def get_database() -> Database:
    """Return the shared MongoDB database used by every application module."""
    global _client
    load_env_file()
    if _client is None:
        with _lock:
            if _client is None:
                uri = os.getenv("PHARMACY_MONGODB_URI", "mongodb://localhost:27017")
                _client = MongoClient(uri, serverSelectionTimeoutMS=5000)
    database_name = os.getenv("PHARMACY_DATABASE_NAME", "pharmacy_decision_support")
    return _client[database_name]


def close_database() -> None:
    global _client
    with _lock:
        if _client is not None:
            _client.close()
            _client = None
