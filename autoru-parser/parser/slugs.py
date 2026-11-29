"""Человекочитаемые значения фильтров → сегменты URL Auto.ru (только путь, без «?»)."""
from __future__ import annotations

import re

# категория фильтра → сегмент пути на сайте
CATEGORY_PATHS = {"cars": "cars", "moto": "motorcycle", "trucks": "lcv"}
PATH_CATEGORIES = {v: k for k, v in CATEGORY_PATHS.items()}

# регион → сегмент пути. Остальные регионы ищутся по всей России и фильтруются по тексту
REGION_SLUGS = {
    "москва": ("moskva", "Москва"),
    "санкт-петербург": ("sankt-peterburg", "Санкт-Петербург"),
    "спб": ("sankt-peterburg", "Санкт-Петербург"),
    "питер": ("sankt-peterburg", "Санкт-Петербург"),
    "россия": ("rossiya", "Россия"),
}

# марки, у которых slug на сайте не совпадает с названием
MARK_ALIASES = {
    "mercedes_benz": "mercedes", "мерседес": "mercedes", "lada": "vaz", "лада": "vaz", "ваз": "vaz",
    "lada_ваз": "vaz", "газ": "gaz", "уаз": "uaz", "бмв": "bmw", "тойота": "toyota", "ауди": "audi",
    "киа": "kia", "хендай": "hyundai", "хендэ": "hyundai", "фольксваген": "volkswagen", "vw": "volkswagen",
}


def slugify(text: str | None) -> str:
    text = (text or "").strip().lower()
    return re.sub(r"[^0-9a-zа-яё]+", "_", text).strip("_")


def mark_slug(mark: str | None) -> str:
    s = slugify(mark)
    return MARK_ALIASES.get(s, s)


def region_slug(region: str | None) -> tuple[str, str | None]:
    """→ (slug, метка региона) или ("rossiya", None), если регион нужно фильтровать по тексту."""
    key = (region or "").strip().lower()
    if not key:
        return "rossiya", None
    if key in REGION_SLUGS:
        return REGION_SLUGS[key]
    if re.fullmatch(r"[a-z0-9_-]+", key):  # пользователь ввёл slug Авто.ру напрямую
        return key, None
    return "rossiya", None
