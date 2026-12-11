"""Load deployment settings and keep existing collector key names compatible."""

import os
from pathlib import Path
from urllib.parse import unquote

from dotenv import load_dotenv

SERVER_DIR = Path(__file__).resolve().parent

API_KEY_NAMES = (
    ("KMA_API_KEY", "KMA_SERVICE_KEY"),
    ("SEOUL_API_KEY", "SEOUL_OPEN_API_KEY", "SEOUL_BIKE_HISTORY_API_KEY"),
)


def load_settings():
    load_dotenv(SERVER_DIR / ".env", encoding="utf-8-sig")
    load_dotenv(SERVER_DIR.parent / ".env", encoding="utf-8-sig")
    for names in API_KEY_NAMES:
        fallback = next((os.environ[name].strip() for name in names
                         if os.getenv(name, "").strip()), "")
        if not fallback:
            continue
        for name in names:
            value = os.getenv(name, "").strip() or fallback
            os.environ[name] = unquote(value) if name.startswith("KMA_") else value
