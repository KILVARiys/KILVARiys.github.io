"""Константы парсера: адреса, задержки, лимиты."""

import os
from pathlib import Path

SITE = "https://www.wildberries.ru"
SEARCH_PAGE = SITE + "/catalog/0/search.aspx"

# Открытый статический JSON с деревом категорий (отдаётся без защиты).
MENU_URL = "https://static-basket-01.wbbasket.ru/vol0/data/main-menu-ru-ru-v3.json"

# Признаки ответа, в котором сайт получает товары выдачи.
SEARCH_API_MARK = "/u-search/exactmatch/"
CATALOG_MARK = "resultset=catalog"
FILTERS_MARK = "resultset=filters"

PAGE_SIZE = 100  # товаров в одной странице выдачи WB

# Постоянный профиль браузера, чтобы не проходить проверку сайта при каждом
# запуске. Лежит в LOCALAPPDATA: Chromium не запускается с профилем по пути
# с кириллицей (например, «Документы/портфолио»).
BROWSER_CHANNELS = ("chrome", "msedge", None)  # None — Chromium из Playwright
PROFILE_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "wb-parser" / "browser_profile"

# Вежливые задержки.
SCROLL_PAUSE = (1.2, 2.0)     # пауза между прокрутками, сек
STATIC_PAUSE = 0.2            # пауза между запросами к статике
IDLE_ROUNDS_LIMIT = 8         # прокруток без новой страницы = конец выдачи
FIRST_PAGE_TIMEOUT = 45       # ждать первую страницу выдачи, сек
MANUAL_CHECK_TIMEOUT = 120    # ждать, пока пользователь пройдёт проверку, сек
MAX_SCAN = 5000               # максимум просматриваемых товаров за один запуск

# Сортировка: подпись -> (параметр sort на сайте, колонка, по возрастанию)
SORTS = {
    "По популярности": ("popular", None, False),
    "Цена: по возрастанию": ("priceup", "Цена, ₽", True),
    "Цена: по убыванию": ("pricedown", "Цена, ₽", False),
    "По рейтингу": ("rate", "Рейтинг товара", False),
    "По количеству отзывов": ("popular", "Отзывы", False),
    "По размеру скидки": ("popular", "Скидка, %", False),
}

LIMIT_OPTIONS = [50, 100, 300, 500, 1000]

NO_DATA = "Нет данных"
