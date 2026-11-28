"""Разбор товаров из JSON-ответа поисковой выдачи WB."""

from .config import SITE


def _price_rub(value) -> float | None:
    # Цены в ответе WB указаны в копейках.
    return round(value / 100, 2) if isinstance(value, (int, float)) and value > 0 else None


def parse_product(raw: dict) -> dict | None:
    """Привести товар из выдачи к плоскому словарю. None — если нет артикула."""
    nm_id = raw.get("id")
    if not nm_id:
        return None

    # У товара может быть несколько размеров с разной ценой — берём минимальную.
    prices = [
        s.get("price") for s in raw.get("sizes") or [] if isinstance(s.get("price"), dict)
    ]
    current = min((p for p in (_price_rub(x.get("product")) for x in prices) if p), default=None)
    old = None
    if current is not None:
        olds = [
            _price_rub(x.get("basic"))
            for x in prices
            if _price_rub(x.get("product")) == current
        ]
        old = next((o for o in olds if o), None)
    discount = None
    if current and old and old > current:
        discount = round((1 - current / old) * 100)
    elif current and old:
        discount = 0

    return {
        "id": int(nm_id),
        "name": raw.get("name") or None,
        "brand": raw.get("brand") or None,
        "subject_id": raw.get("subjectId"),
        "url": f"{SITE}/catalog/{nm_id}/detail.aspx",
        "image": None,  # заполняется из карточек на странице
        "price": current,
        "old_price": old,
        "discount": discount,
        # reviewRating — рейтинг с десятыми, как на сайте; rating — округлённый.
        "rating": raw.get("reviewRating", raw.get("rating")),
        "feedbacks": raw.get("feedbacks"),
        "supplier": raw.get("supplier") or None,
        # supplierRating — рейтинг продавца, отдельное поле от рейтинга товара.
        "supplier_rating": raw.get("supplierRating"),
        "stock": raw.get("totalQuantity"),
        "pics": raw.get("pics"),
    }
