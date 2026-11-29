"""Параметры поиска и клиентская фильтрация нормализованных объявлений.

Все фильтры необязательны и применяются совместно (логическое И).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from typing import Any, Iterable

CATEGORIES = {"cars": "Легковые", "moto": "Мотоциклы", "trucks": "Коммерческий транспорт"}
SELLER_TYPES = {"": "Все", "private": "Частное лицо", "dealer": "Дилер"}

# Режимы обработки объявлений без рейтинга продавца
RATING_MODES = {
    "show": "Показывать объявления без рейтинга",
    "exclude": "Исключать объявления без рейтинга при фильтре по рейтингу",
    "only": "Только объявления с доступным рейтингом",
}


@dataclass
class SearchFilters:
    category: str = "cars"
    mark: str = ""
    model: str = ""
    price_min: int | None = None
    price_max: int | None = None
    year_min: int | None = None
    year_max: int | None = None
    mileage_min: int | None = None
    mileage_max: int | None = None
    rating_min: float | None = None
    rating_max: float | None = None
    reviews_min: int | None = None
    reviews_max: int | None = None
    region: str = ""
    seller_type: str = ""          # "", "private", "dealer"
    body_type: str = ""            # человекочитаемое значение, например «Седан»
    engine_type: str = ""
    transmission: str = ""
    owners_max: int | None = None
    rating_mode: str = "show"
    limit: int = 100
    fetch_details: bool = False    # открывать карточку каждого объявления (владельцы, дата, VIN)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SearchFilters":
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in (data or {}).items() if k in known})

    def validate(self) -> list[str]:
        """Возвращает список ошибок в параметрах (пустой — всё корректно)."""
        errors = []
        pairs = [
            ("price_min", "price_max", "Цена"),
            ("year_min", "year_max", "Год выпуска"),
            ("mileage_min", "mileage_max", "Пробег"),
            ("rating_min", "rating_max", "Рейтинг продавца"),
            ("reviews_min", "reviews_max", "Количество отзывов"),
        ]
        for lo, hi, title in pairs:
            a, b = getattr(self, lo), getattr(self, hi)
            if a is not None and a < 0 or b is not None and b < 0:
                errors.append(f"{title}: значения не могут быть отрицательными")
            if a is not None and b is not None and a > b:
                errors.append(f"{title}: «от» больше, чем «до»")
        for v in (self.rating_min, self.rating_max):
            if v is not None and v > 5:
                errors.append("Рейтинг продавца: максимум 5.0")
                break
        if self.category not in CATEGORIES:
            errors.append(f"Неизвестная категория: {self.category}")
        if not 1 <= int(self.limit or 0) <= 2000:
            errors.append("Количество объявлений: от 1 до 2000")
        return errors

    @property
    def has_rating_filter(self) -> bool:
        return any(v is not None for v in (self.rating_min, self.rating_max, self.reviews_min, self.reviews_max))


def _in_range(value: float | int | None, lo, hi) -> bool:
    """Проверка диапазона. Объявление без значения не проходит заданный диапазон."""
    if lo is None and hi is None:
        return True
    if value is None:
        return False
    if lo is not None and value < lo:
        return False
    if hi is not None and value > hi:
        return False
    return True


def _contains(haystack: Iterable[str | None], needle: str) -> bool:
    needle = needle.strip().lower()
    if not needle:
        return True
    return any(needle in (h or "").lower() for h in haystack)


def _equals_any(haystack: Iterable[str | None], needle: str) -> bool:
    needle = needle.strip().lower()
    if not needle:
        return True
    return any(needle == (h or "").strip().lower() for h in haystack)


def _mark_ok(offer: dict[str, Any], mark: str) -> bool:
    if not mark.strip():
        return True
    from parser.slugs import mark_slug
    wanted = mark_slug(mark)
    return any(h and mark_slug(str(h)) == wanted for h in (offer.get("mark"), offer.get("mark_code")))


def matches(offer: dict[str, Any], f: SearchFilters, skip_owners: bool = False) -> bool:
    """True, если нормализованное объявление проходит все заданные фильтры.

    skip_owners — не проверять владельцев (их узнаём позже, со страницы объявления).
    """
    if f.category and offer.get("category") and offer["category"] != f.category:
        return False
    if not _mark_ok(offer, f.mark):
        return False
    # «530i» у Авто.ру — модификация модели «5 серии», поэтому ищем и в названии/модификации
    if not _contains([offer.get("model"), offer.get("model_code"), offer.get("title"), offer.get("modification")], f.model):
        return False
    if not _in_range(offer.get("price"), f.price_min, f.price_max):
        return False
    if not _in_range(offer.get("year"), f.year_min, f.year_max):
        return False
    if not _in_range(offer.get("mileage"), f.mileage_min, f.mileage_max):
        return False
    if not _contains([offer.get("region"), offer.get("city")], f.region):
        return False
    if f.seller_type and offer.get("seller_type_code") != f.seller_type:
        return False
    # «Универсал» находит и «Универсал 5 дв.»
    if not _contains([offer.get("body_type")], f.body_type):
        return False
    if not _equals_any([offer.get("engine_type")], f.engine_type):
        return False
    if not _equals_any([offer.get("transmission")], f.transmission):
        return False
    if not skip_owners and f.owners_max is not None and (offer.get("owners") is None or offer["owners"] > f.owners_max):
        return False
    return _rating_ok(offer, f)


def _rating_ok(offer: dict[str, Any], f: SearchFilters) -> bool:
    rating, reviews = offer.get("seller_rating"), offer.get("seller_reviews")
    has_rating = rating is not None
    if f.rating_mode == "only" and not has_rating:
        return False
    if not has_rating and f.rating_mode == "show":
        # Нет рейтинга — фильтр по рейтингу/отзывам не применяется, объявление показывается
        return True
    if not _in_range(rating, f.rating_min, f.rating_max):
        return False
    return _in_range(reviews, f.reviews_min, f.reviews_max)


def apply_filters(offers: Iterable[dict[str, Any]], f: SearchFilters) -> list[dict[str, Any]]:
    return [o for o in offers if matches(o, f)]
