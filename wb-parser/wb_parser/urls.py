"""Построение адреса стартовой страницы выдачи."""

from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from .config import SEARCH_PAGE, SITE


def _price_param(price_min: float, price_max: float) -> str | None:
    """priceU — фильтр цены самого сайта, в копейках. Сокращает число страниц."""
    if price_min <= 0 and price_max <= 0:
        return None
    hi = price_max if price_max > 0 else 10_000_000
    return f"{int(price_min * 100)};{int(hi * 100)}"


def build_start_url(
    *,
    query: str = "",
    category_url: str = "",
    custom_url: str = "",
    sort: str = "popular",
    price_min: float = 0,
    price_max: float = 0,
) -> str:
    """Приоритет: своя ссылка → категория → поисковый запрос."""
    if custom_url:
        parsed = urlparse(custom_url.strip())
        host = parsed.netloc.lower()
        if parsed.scheme not in ("http", "https") or not (
            host == "wildberries.ru" or host.endswith(".wildberries.ru")
        ):
            raise ValueError("Ссылка должна вести на wildberries.ru")
        base = urlunparse(("https", "www.wildberries.ru", parsed.path, "", "", ""))
        params = dict(parse_qsl(parsed.query))
    elif category_url:
        base, params = SITE + category_url, {}
    elif query.strip():
        base, params = SEARCH_PAGE, {"search": query.strip()}
    else:
        raise ValueError("Укажите поисковый запрос, категорию или ссылку")

    params.pop("page", None)
    params["sort"] = sort
    price = _price_param(price_min, price_max)
    if price:
        params["priceU"] = price
    return f"{base}?{urlencode(params, safe=';')}"
