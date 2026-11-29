"""Приведение сырого объявления (формат Авто.ру) к плоскому словарю.

Правила:
* отсутствующие значения → None (в интерфейсе и экспорте выводится «Нет данных»/пусто);
* рейтинг продавца берётся только из полей продавца/салона. Рейтинги автомобиля,
  модели или каталога (например reviews_count из breadcrumbs) никогда не используются;
* числа проверяются: отрицательные и нечисловые значения отбрасываются.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

BODY_TYPES = {
    "SEDAN": "Седан", "HATCHBACK": "Хэтчбек", "HATCHBACK_3_DOORS": "Хэтчбек 3 дв.",
    "HATCHBACK_5_DOORS": "Хэтчбек 5 дв.", "LIFTBACK": "Лифтбек", "ALLROAD": "Внедорожник",
    "ALLROAD_3_DOORS": "Внедорожник 3 дв.", "ALLROAD_5_DOORS": "Внедорожник 5 дв.",
    "WAGON": "Универсал", "WAGON_5_DOORS": "Универсал", "COUPE": "Купе", "MINIVAN": "Минивэн",
    "PICKUP": "Пикап", "LIMOUSINE": "Лимузин", "VAN": "Фургон", "CABRIO": "Кабриолет",
    "ROADSTER": "Родстер", "COMPACTVAN": "Компактвэн",
}
ENGINE_TYPES = {
    "GASOLINE": "Бензин", "DIESEL": "Дизель", "HYBRID": "Гибрид", "ELECTRO": "Электро",
    "LPG": "Газ", "GAS": "Газ", "TURBO": "Бензин (турбо)",
}
TRANSMISSIONS = {
    "AUTOMATIC": "Автомат", "MECHANICAL": "Механика", "ROBOT": "Робот", "VARIATOR": "Вариатор",
    "AUTO": "Автомат",
}
DRIVES = {
    "FORWARD_CONTROL": "Передний", "REAR_DRIVE": "Задний", "ALL_WHEEL_DRIVE": "Полный",
    "ALL": "Полный", "FRONT": "Передний", "REAR": "Задний",
}
CONDITIONS = {"CONDITION_OK": "Не требует ремонта", "CONDITION_BROKEN": "Битый / не на ходу"}
SECTIONS = {"NEW": "Новый", "USED": "С пробегом"}
SELLER_TYPES = {"PRIVATE": ("private", "Частное лицо"), "COMMERCIAL": ("dealer", "Дилер"),
                "DEALER": ("dealer", "Дилер")}
CATEGORY_CODES = {"CARS": "cars", "MOTO": "moto", "TRUCKS": "trucks"}


def _get(d: Any, *path: str) -> Any:
    for key in path:
        if not isinstance(d, dict):
            return None
        d = d.get(key)
    return d


def _first(*values: Any) -> Any:
    for v in values:
        if v not in (None, "", [], {}):
            return v
    return None


def to_number(value: Any, kind=int, lo: float = 0, hi: float | None = None):
    """Безопасно превращает значение в число. Мусор и выход за диапазон → None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        cleaned = re.sub(r"[\s ₽]", "", value).replace(",", ".")
        if not cleaned:
            return None
        value = cleaned
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if num != num or num < lo or (hi is not None and num > hi):  # NaN / диапазон
        return None
    return int(round(num)) if kind is int else round(num, 2)


def _human(code: Any, mapping: dict[str, str]) -> str | None:
    if not code:
        return None
    return mapping.get(str(code).upper(), str(code))


def _parse_date(value: Any) -> str | None:
    """Таймстемп в мс/с или ISO-строка → 'YYYY-MM-DD HH:MM' (UTC)."""
    if value in (None, ""):
        return None
    try:
        ts = float(value)
        if ts > 1e11:
            ts /= 1000
        return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError, OSError, OverflowError):
        pass
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return None


def _photos(state: dict) -> list[str]:
    urls = []
    for img in state.get("image_urls") or []:
        sizes = img.get("sizes") if isinstance(img, dict) else None
        if isinstance(sizes, dict) and sizes:
            preferred = next((sizes[k] for k in ("1200x900", "1200x900n", "456x342", "320x240") if k in sizes), None)
            url = preferred or next(iter(sizes.values()))
        elif isinstance(img, str):
            url = img
        else:
            url = _get(img, "url")
        if url:
            urls.append("https:" + url if str(url).startswith("//") else str(url))
    return urls


def _seller_rating(raw: dict) -> tuple[float | None, int | None]:
    """Рейтинг и число отзывов ПРОДАВЦА. Только явные поля продавца/салона."""
    seller, salon = raw.get("seller") or {}, raw.get("salon") or {}
    rating = _first(raw.get("seller_rating"), seller.get("rating"), _get(seller, "rating_info", "value"),
                    salon.get("rating"), _get(salon, "rating_info", "value"))
    reviews = _first(raw.get("seller_reviews_count"), seller.get("reviews_count"),
                     _get(seller, "rating_info", "reviews_count"), salon.get("reviews_count"),
                     _get(salon, "rating_info", "reviews_count"))
    return to_number(rating, float, 0, 5), to_number(reviews, int, 0)


def _old_price(raw: dict, price: int | None) -> int | None:
    history = raw.get("price_history") or []
    prices = [to_number(_first(h.get("price"), h.get("rur_price"))) for h in history if isinstance(h, dict)]
    prices = [p for p in prices if p]
    if len(prices) >= 2 and price and prices[-2] > price:
        return prices[-2]
    discount = to_number(_get(raw, "discount_options", "max_discount"))
    if discount and price:
        return price + discount
    return None


def _build_url(raw: dict, category: str, mark: str | None, model: str | None, section: str | None) -> str | None:
    url = _first(raw.get("url"), raw.get("mobile_url"))
    if url:
        return url
    oid = raw.get("id")
    if not oid:
        return None
    sec = (section or "used").lower()
    if mark and model:
        return f"https://auto.ru/{category}/{sec}/sale/{mark.lower()}/{model.lower()}/{oid}/"
    return f"https://auto.ru/{category}/{sec}/sale/{oid}/"


def normalize_offer(raw: dict[str, Any], category_hint: str = "cars") -> dict[str, Any]:
    """Возвращает нормализованное объявление. Бросает ValueError, если нет ID."""
    if not isinstance(raw, dict):
        raise ValueError("объявление не является объектом")
    if raw.get("_normalized"):  # источник уже отдал плоское объявление (разбор HTML)
        offer = {k: v for k, v in raw.items() if k != "_normalized"}
        if not offer.get("id"):
            raise ValueError("у объявления нет ID")
        return offer
    oid = raw.get("id") or raw.get("offer_id")
    if not oid:
        raise ValueError("у объявления нет ID")
    if raw.get("hash") and "-" not in str(oid):
        oid = f"{oid}-{raw['hash']}"

    category = CATEGORY_CODES.get(str(raw.get("category", "")).upper(), category_hint)
    vehicle = _first(raw.get("car_info"), raw.get("moto_info"), raw.get("truck_info"), raw.get("vehicle_info")) or {}
    tech = vehicle.get("tech_param") or {}
    docs, state = raw.get("documents") or {}, raw.get("state") or {}
    seller, salon = raw.get("seller") or {}, raw.get("salon") or {}
    location = _first(seller.get("location"), salon.get("place")) or {}

    mark_code = _first(vehicle.get("mark"), _get(vehicle, "mark_info", "code"))
    model_code = _first(vehicle.get("model"), _get(vehicle, "model_info", "code"))
    mark = _first(_get(vehicle, "mark_info", "name"), mark_code)
    model = _first(_get(vehicle, "model_info", "name"), model_code)
    year = to_number(_first(docs.get("year"), _get(raw, "vehicle", "year")), int, 1900, 2100)
    modification = _first(tech.get("human_name"), _get(vehicle, "configuration", "human_name"))
    title = _first(raw.get("title"), " ".join(str(p) for p in (mark, model, modification) if p) or None)
    if title and year and str(year) not in title:
        title = f"{title}, {year}"

    price = to_number(_first(_get(raw, "price_info", "rur_price"), _get(raw, "price_info", "price"), raw.get("price")))
    displacement = to_number(_first(tech.get("displacement"), vehicle.get("displacement")))
    volume = round(displacement / 1000, 1) if displacement and displacement > 50 else (displacement or None)

    seller_type_raw = str(_first(raw.get("seller_type"), "")).upper()
    seller_type_code, seller_type = SELLER_TYPES.get(seller_type_raw, (None, None))
    rating, reviews = _seller_rating(raw)
    section = raw.get("section")

    vin = docs.get("vin")
    if vin and ("*" in str(vin) or len(str(vin)) != 17):
        vin = None  # скрытый/частичный VIN не сохраняем

    return {
        "id": str(oid),
        "category": category,
        "title": title,
        "mark": mark, "mark_code": mark_code,
        "model": model, "model_code": model_code,
        "modification": modification,
        "year": year,
        "price": price,
        "old_price": _old_price(raw, price),
        "mileage": to_number(_first(state.get("mileage"), raw.get("mileage")), int, 0, 5_000_000),
        "body_type": _human(_first(_get(vehicle, "configuration", "body_type"), vehicle.get("body_type")), BODY_TYPES),
        "engine_type": _human(_first(tech.get("engine_type"), vehicle.get("engine_type")), ENGINE_TYPES),
        "engine_volume": volume,
        "power": to_number(_first(tech.get("power"), vehicle.get("horse_power")), int, 1, 3000),
        "transmission": _human(_first(tech.get("transmission"), vehicle.get("transmission")), TRANSMISSIONS),
        "drive": _human(_first(tech.get("gear_type"), vehicle.get("drive")), DRIVES),
        "owners": to_number(docs.get("owners_number"), int, 0, 50),
        "region": _first(_get(location, "region_info", "name"), location.get("region")),
        "city": _first(location.get("city"), _get(location, "region_info", "city"), location.get("address")),
        "condition": _first(_human(state.get("condition"), CONDITIONS), _human(section, SECTIONS)),
        "vin": vin,
        # дата публикации из источника; дата обнаружения хранится отдельно в БД
        "published_at": _parse_date(_first(_get(raw, "additional_info", "creation_date"), raw.get("created"))),
        "url": _build_url(raw, category, mark_code, model_code, section),
        "photos": _photos(state),
        "seller_name": _first(salon.get("name"), seller.get("name")),
        "seller_type": seller_type,
        "seller_type_code": seller_type_code,
        "seller_rating": rating,
        "seller_reviews": reviews,
    }
