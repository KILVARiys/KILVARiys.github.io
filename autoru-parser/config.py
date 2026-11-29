"""Настройки приложения. Значения читаются из .env (см. .env.example)."""
from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


# --- Источник данных -------------------------------------------------------
# autoru_web  — публичные страницы auto.ru через браузер Selenium (по умолчанию, без API)
# autoru_api  — официальный API Авто.ру (https://apiauto.ru/1.0)
# provider    — авторизованный сторонний поставщик данных (HTTP JSON)
DATA_SOURCE = os.getenv("DATA_SOURCE", "autoru_web").strip().lower()

# --- Браузер (autoru_web) ----------------------------------------------------
BROWSER = os.getenv("BROWSER", "chrome").strip().lower()           # chrome | edge
BROWSER_HEADLESS = os.getenv("BROWSER_HEADLESS", "true").strip().lower() not in ("0", "false", "no")
PAGE_LOAD_TIMEOUT = _float("PAGE_LOAD_TIMEOUT", 30.0)
# Пауза между загрузками страниц сайта, с. Не уменьшайте — это бережёт сайт и снижает шанс CAPTCHA
WEB_MIN_INTERVAL = max(2.0, _float("WEB_MIN_INTERVAL", 3.0))
# Сколько ждать ручного прохождения CAPTCHA в видимом браузере (0 — не ждать)
CAPTCHA_WAIT_SEC = _float("CAPTCHA_WAIT_SEC", 120.0)

AUTORU_API_URL = os.getenv("AUTORU_API_URL", "https://apiauto.ru/1.0").rstrip("/")
AUTORU_API_TOKEN = os.getenv("AUTORU_API_TOKEN", "").strip()
AUTORU_SESSION_ID = os.getenv("AUTORU_SESSION_ID", "").strip()
AUTORU_DEALER_ID = os.getenv("AUTORU_DEALER_ID", "").strip()

PROVIDER_URL = os.getenv("PROVIDER_URL", "").strip()
PROVIDER_TOKEN = os.getenv("PROVIDER_TOKEN", "").strip()

# --- Сеть ------------------------------------------------------------------
REQUEST_TIMEOUT = _float("REQUEST_TIMEOUT", 15.0)
# Минимальная пауза между запросами к источнику (секунды).
# Официальные лимиты Авто.ру не опубликованы, поэтому значение консервативное.
MIN_REQUEST_INTERVAL = _float("MIN_REQUEST_INTERVAL", 1.0)
MAX_RETRIES = _int("MAX_RETRIES", 3)
PAGE_SIZE = _int("PAGE_SIZE", 50)
MAX_PAGES = _int("MAX_PAGES", 40)

# --- Мониторинг ------------------------------------------------------------
MONITOR_INTERVALS = {"15 минут": 15, "30 минут": 30, "1 час": 60, "4 часа": 240}
MIN_MONITOR_INTERVAL_MIN = max(15, _int("MIN_MONITOR_INTERVAL_MIN", 15))

# --- Хранилище и логи --------------------------------------------------------
DB_PATH = Path(os.getenv("DB_PATH", BASE_DIR / "data" / "autoru.db"))
LOG_PATH = Path(os.getenv("LOG_PATH", BASE_DIR / "logs" / "app.log"))
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

NO_DATA = "Нет данных"


def setup_logging() -> None:
    root = logging.getLogger()
    if getattr(root, "_autoru_configured", False):
        return
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    file_handler = RotatingFileHandler(LOG_PATH, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    file_handler.setFormatter(fmt)
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    root.addHandler(file_handler)
    root.addHandler(console)
    root.setLevel(LOG_LEVEL)
    root._autoru_configured = True  # type: ignore[attr-defined]
