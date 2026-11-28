"""Параметры фильтрации и проверка товара."""

from dataclasses import dataclass


@dataclass
class Filters:
    price_min: float = 0
    price_max: float = 0          # 0 — без ограничения
    seller_rating_min: float = 0.0
    seller_rating_max: float = 5.0
    rating_min: float = 0.0
    feedbacks_min: int = 0
    feedbacks_max: int = 0        # 0 — без ограничения
    discount_min: int = 0

    @property
    def seller_rating_active(self) -> bool:
        return self.seller_rating_min > 0 or self.seller_rating_max < 5


def _ge(value, bound) -> bool:
    return value is not None and value >= bound


def matches(p: dict, f: Filters) -> bool:
    """Все условия проверяются совместно. Если фильтр задан, а значения нет,
    товар не проходит — проверить условие невозможно."""
    if f.price_min > 0 and not _ge(p["price"], f.price_min):
        return False
    if f.price_max > 0 and (p["price"] is None or p["price"] > f.price_max):
        return False
    if f.seller_rating_active:
        r = p["supplier_rating"]
        if r is None or not (f.seller_rating_min <= r <= f.seller_rating_max):
            return False
    if f.rating_min > 0 and not _ge(p["rating"], f.rating_min):
        return False
    if f.feedbacks_min > 0 and not _ge(p["feedbacks"], f.feedbacks_min):
        return False
    if f.feedbacks_max > 0 and (p["feedbacks"] is None or p["feedbacks"] > f.feedbacks_max):
        return False
    if f.discount_min > 0 and not _ge(p["discount"], f.discount_min):
        return False
    return True
