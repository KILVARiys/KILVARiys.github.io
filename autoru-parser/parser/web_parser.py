"""Разбор HTML страниц Auto.ru (выдача и карточка) без браузера: на вход строка HTML.

На сайте две разметки выдачи:
* «Universal» — легковые (классы ListingItemUniversal-*, хвост класса — хеш сборки);
* классическая — мотоциклы и коммерческий транспорт (классы ListingItem__*).
Классы ищутся по префиксу, поэтому смена хеша в CSS-модулях парсер не ломает.

Рейтинг продавца берётся только из блока продавца (BadgeXRating / IksPill).
«Рейтинг модели» из шапки карточки (CardHead__rating) намеренно игнорируется.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

from bs4 import BeautifulSoup, Tag

from parser.normalizer import to_number
from parser.slugs import PATH_CATEGORIES

OFFER_URL_RE = re.compile(
    r"auto\.ru/(?P<cat>[a-z]+)/(?P<section>used|new)/(?:sale|group)/(?P<mark>[^/]+)/(?:(?P<model>[^/]+)/)?"
    r"(?:\d+/)*(?P<id>\d+-[0-9a-f]+)/?")

MONTHS = {"январ": 1, "феврал": 2, "март": 3, "апрел": 4, "ма": 5, "июн": 6, "июл": 7, "август": 8,
          "сентябр": 9, "октябр": 10, "ноябр": 11, "декабр": 12}
FUELS = [("гибрид", "Гибрид"), ("дизель", "Дизель"), ("бензин", "Бензин"), ("электро", "Электро"),
         ("газ", "Газ")]
DRIVES = [("передн", "Передний"), ("задн", "Задний"), ("полн", "Полный")]
GEARS = [("автомат", "Автомат"), ("механ", "Механика"), ("робот", "Робот"), ("вариатор", "Вариатор")]
COLORS = {"белый", "чёрный", "черный", "серый", "серебристый", "синий", "красный", "зелёный", "зеленый",
          "коричневый", "бежевый", "голубой", "золотистый", "оранжевый", "жёлтый", "желтый", "фиолетовый",
          "пурпурный", "розовый"}
CAPTCHA_MARKERS = ("showcaptcha", "checkcaptcha", "smartcaptcha", "я не робот", "вы не робот")


def soup_of(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "lxml")


def _cls(prefix: str) -> re.Pattern:
    return re.compile(rf"^{re.escape(prefix)}")


def _text(el: Tag | None) -> str | None:
    if el is None:
        return None
    t = re.sub(r"\s+", " ", el.get_text(" ", strip=True).replace("\xa0", " ")).strip()
    return t or None


def is_captcha(html: str, url: str = "") -> bool:
    low = (url + " " + html[:20000]).lower()
    return any(m in low for m in CAPTCHA_MARKERS)


def parse_offer_url(url: str) -> dict[str, str] | None:
    m = OFFER_URL_RE.search(url or "")
    if not m:
        return None
    d = m.groupdict()
    d["category"] = PATH_CATEGORIES.get(d["cat"], d["cat"])
    return d


def parse_relative_date(text: str | None, now: datetime | None = None) -> str | None:
    """«23 ноября», «сегодня», «вчера», «17 часов назад», «5 минут назад» → 'YYYY-MM-DD[ HH:MM]'."""
    if not text:
        return None
    now = now or datetime.now()
    t = text.lower().replace("\xa0", " ").strip()
    m = re.search(r"(\d+)\s*(минут|час|дн|день)", t)
    if "назад" in t and m:
        n, unit = int(m.group(1)), m.group(2)
        delta = timedelta(minutes=n) if unit == "минут" else timedelta(hours=n) if unit == "час" else timedelta(days=n)
        return (now - delta).strftime("%Y-%m-%d %H:%M")
    if "сегодня" in t:
        return now.strftime("%Y-%m-%d")
    if "вчера" in t:
        return (now - timedelta(days=1)).strftime("%Y-%m-%d")
    m = re.search(r"(\d{1,2})\s+([а-я]+)(?:\s+(\d{4}))?", t)
    if m:
        month = next((num for stem, num in sorted(MONTHS.items(), key=lambda kv: -len(kv[0]))
                      if m.group(2).startswith(stem)), None)
        if month:
            year = int(m.group(3)) if m.group(3) else (now.year if month <= now.month else now.year - 1)
            try:
                return datetime(year, month, int(m.group(1))).strftime("%Y-%m-%d")
            except ValueError:
                return None
    return None


def parse_specs(cells: list[str]) -> dict[str, Any]:
    """Разбор строк характеристик в любом порядке."""
    out: dict[str, Any] = {"engine_volume": None, "power": None, "engine_type": None, "drive": None,
                           "transmission": None, "body_type": None}
    for raw in cells:
        cell = raw.replace("\xa0", " ")
        low = cell.lower()
        is_engine = bool(re.search(r"л\.с\.|см³|кВт|\d[.,]\d\s*л\b", cell))
        if is_engine:
            if (m := re.search(r"(\d+[.,]\d)\s*л\b", cell)):
                out["engine_volume"] = float(m.group(1).replace(",", "."))
            elif (m := re.search(r"([\d\s]+)\s*см³", cell)):
                out["engine_volume"] = round(int(re.sub(r"\D", "", m.group(1))) / 1000, 1)
            if (m := re.search(r"(\d+)\s*л\.с\.", cell)):
                out["power"] = int(m.group(1))
        if is_engine:
            fuel = next((v for k, v in FUELS if re.search(rf"(?<![а-я]){k}", low)), None)
        else:  # отдельная ячейка «Дизель», но не «Газель»
            fuel = next((v for k, v in FUELS if re.fullmatch(rf"{k}[а-я]*(\s*\(.*\))?", low.strip())
                         and not low.startswith("газел")), None)
        if fuel and out["engine_type"] is None:
            out["engine_type"] = fuel
        if is_engine or fuel:
            continue
        drive = next((v for k, v in DRIVES if low.startswith(k)), None)
        if drive and out["drive"] is None:
            out["drive"] = drive
            continue
        gear = next((v for k, v in GEARS if k in low), None)
        if gear and out["transmission"] is None:
            out["transmission"] = gear
            continue
        if re.search(r"\d+\s*передач", low) or low in COLORS or "цилиндр" in low or low in {"цепь", "ремень", "кардан"}:
            continue
        if out["body_type"] is None and len(cell) < 40:
            body = cell.strip()
            out["body_type"] = body[:1].upper() + body[1:]
    return out


def price_of(text: str | None) -> int | None:
    """«1 030 000 ₽», «от 2 293 300 ₽» → число."""
    if not text or not re.search(r"\d", text):
        return None
    digits = re.sub(r"\D", "", text.split("₽")[0])
    return to_number(digits) if digits else None


def _clean_city(text: str | None) -> str | None:
    return re.sub(r"\s*\(.*?\)\s*", " ", text).strip() or None if text else None


def _clean_title(text: str | None) -> str | None:
    return re.sub(r",\s*[\d\s]+км\s*$", "", text).strip() if text else None


def _best_image(img: Tag | None) -> str | None:
    if img is None:
        return None
    srcset = img.get("srcset") or ""
    candidates = [p.strip().split(" ")[0] for p in srcset.split(",") if p.strip()]
    url = candidates[-1] if candidates else img.get("src")
    if not url:
        return None
    return "https:" + url if url.startswith("//") else url


def _mark_model_names(title: str | None, mark_code: str, model_code: str | None) -> tuple[str, str | None]:
    """Имя марки — префикс заголовка, совпадающий со slug марки (BMW, Harley-Davidson)."""
    words = (title or "").split()
    norm = lambda s: re.sub(r"[^0-9a-zа-яё]+", "_", s.lower()).strip("_")  # noqa: E731
    for i in range(1, min(4, len(words)) + 1):
        if norm(" ".join(words[:i])) == mark_code:
            rest = " ".join(words[i:])
            model = None
            if model_code:
                for j in range(1, min(4, len(words) - i) + 1):
                    if norm(" ".join(words[i:i + j])) == model_code:
                        model = " ".join(words[i:i + j])
                        break
            return " ".join(words[:i]), model or (rest.split(" ")[0] if rest and not model_code else model_code)
    return mark_code.replace("_", " ").title(), model_code


def _base_offer(link: Tag, title: str | None) -> dict[str, Any] | None:
    url = (link.get("href") or "").split("?")[0]
    info = parse_offer_url(url)
    if not info:
        return None
    mark, model = _mark_model_names(title, info["mark"], info.get("model"))
    return {
        "_normalized": True,
        "id": info["id"], "category": info["category"], "url": url, "title": title,
        "mark": mark, "mark_code": info["mark"], "model": model, "model_code": info.get("model"),
        "modification": None, "condition": "Новый" if info["section"] == "new" else "С пробегом",
        "old_price": None, "owners": None, "vin": None, "published_at": None,
        "seller_reviews": None,  # на сайте в выдаче и карточке не показывается
    }


def _seller_rating(block: Tag | None) -> float | None:
    if block is None:
        return None
    pill = block.find(class_=_cls("BadgeXRating")) or block.find(class_=_cls("IksPill"))
    return to_number(_text(pill), float, 0, 5) if pill else None


def _parse_universal(item: Tag) -> dict[str, Any] | None:
    link = item.find("a", class_="ListingItemTitle__link")
    if link is None:
        return None
    title = _clean_title(_text(link))
    offer = _base_offer(link, title)
    if offer is None:
        return None
    specs = [_text(c) or "" for c in item.find_all(class_=_cls("ListingItemUniversalSpecs__spec-"))]
    offer.update(parse_specs(specs))
    cond = item.find(class_=_cls("ListingItemUniversalCondition-"))
    texts = [t for t in (cond.stripped_strings if cond else [])]
    offer["year"] = next((to_number(t, int, 1900, 2100) for t in texts if re.fullmatch(r"\d{4}", t)), None)
    km = next((t for t in texts if "км" in t), None)
    offer["mileage"] = to_number(km.replace("км", "")) if km else (0 if offer["condition"] == "Новый" else None)
    price_block = item.find(class_=_cls("ListingItemUniversalPrice__title-")) or item.find(
        class_=_cls("ListingItemUniversalPrice-"))
    offer["price"] = price_of(next(iter(price_block.stripped_strings), None)) if price_block else None
    seller = item.find(class_=_cls("ListingItemUniversalSeller-"))
    name = seller.find(class_=_cls("ListingItemUniversalSeller__sellerName-")) if seller else None
    is_dealer = bool(seller and seller.find("a", href=re.compile(r"/diler")))
    offer["seller_name"] = _text(name)
    offer["seller_type"], offer["seller_type_code"] = ("Дилер", "dealer") if is_dealer else ("Частное лицо", "private")
    offer["seller_rating"] = _seller_rating(seller)
    offer["city"] = _clean_city(_text(item.find(class_="MetroListPlace__regionName")))
    offer["region"] = None
    img = item.find("img", class_="LazyImage__image")
    offer["photos"] = [u for u in [_best_image(img)] if u]
    return offer


def _parse_classic(item: Tag) -> dict[str, Any] | None:
    link = item.find("a", class_="ListingItemTitle__link")
    if link is None:
        return None
    title = _clean_title(_text(link))
    offer = _base_offer(link, title)
    if offer is None:
        return None
    cells = [_text(c) or "" for c in item.select(".ListingItemTechSummaryDesktop__cell")]
    parts = [p.strip() for c in cells for p in c.split("/")] if cells else []
    subtitle = _text(item.find(class_="ListingItemTitle__subtitle"))
    specs = parse_specs(([subtitle] if subtitle else []) + parts)
    offer.update(specs)
    offer["year"] = to_number(_text(item.find(class_="ListingItem__year")), int, 1900, 2100)
    km = _text(item.find(class_="ListingItem__kmAge"))
    offer["mileage"] = to_number(km.replace("км", "")) if km and "км" in km else (
        0 if offer["condition"] == "Новый" else None)
    price = item.find(class_="ListingItemPrice__content")
    offer["price"] = price_of(next(iter(price.stripped_strings), None)) if price else None
    salon = item.find(class_="ListingItem__salonName")
    offer["seller_name"] = _text(salon)
    offer["seller_type"], offer["seller_type_code"] = ("Дилер", "dealer") if salon else ("Частное лицо", "private")
    offer["seller_rating"] = _seller_rating(item.find(class_="ListingItem__kmAgeAndSalonInfo"))
    place = item.find(class_="ListingItem__place")
    offer["city"] = _clean_city(_text(place.find(class_="MetroListPlace__regionName"))) if place else None
    offer["region"] = None
    offer["published_at"] = parse_relative_date(_text(place.find(class_="MetroListPlace__content")) if place else None)
    img = item.find("img")
    offer["photos"] = [u for u in [_best_image(img)] if u]
    return offer


def parse_listing(html: str) -> tuple[list[dict[str, Any]], int]:
    """→ (объявления, число карточек, которые не удалось разобрать)."""
    soup = soup_of(html)
    items = soup.find_all("div", class_=_cls("ListingItemUniversal-"))
    parser = _parse_universal
    if not items:
        items, parser = soup.find_all("div", class_="ListingItem"), _parse_classic
    offers, failed = [], 0
    for item in items:
        try:
            offer = parser(item)
        except Exception:  # одна сломанная карточка не останавливает разбор
            offer = None
        if offer is None:
            # рекламные/промо-блоки без ссылки на объявление не считаем ошибкой
            if item.find("a", href=OFFER_URL_RE):
                failed += 1
            continue
        offers.append(offer)
    return offers, failed


def listing_links(html: str, region: str, category_path: str, mark: str | None = None) -> list[tuple[str, str]]:
    """Ссылки на вложенные разделы выдачи (марки внутри категории или модели внутри марки).

    Возвращает только пути без параметров — их разрешает robots.txt.
    """
    base = f"/{region}/{category_path}/" + (f"{mark}/" if mark else "")
    pattern = re.compile(rf"^(?:https://auto\.ru)?{re.escape(base)}([a-z0-9_]+)/all/$")
    seen, out = set(), []
    for a in soup_of(html).find_all("a", href=True):
        m = pattern.match(a["href"])
        if m and m.group(1) not in seen and m.group(1) not in {"used", "new", "all"}:
            seen.add(m.group(1))
            out.append((m.group(1), _text(a) or m.group(1)))
    return out


def parse_card(html: str) -> dict[str, Any]:
    """Дополнительные поля со страницы объявления."""
    soup = soup_of(html)
    rows: dict[str, str] = {}
    for li in soup.find_all("li", class_=_cls("CardInfoSummary")):
        parts = list(li.stripped_strings)
        if len(parts) >= 2:
            rows[parts[0]] = " ".join(parts[1:]).replace("\xa0", " ")
    out: dict[str, Any] = {}
    if "Владельцы" in rows:
        out["owners"] = to_number(re.sub(r"\D", "", rows["Владельцы"]) or None, int, 0, 50)
    if "Состояние" in rows:
        out["condition"] = rows["Состояние"]
    if rows.get("Год выпуска"):
        out["year"] = to_number(rows["Год выпуска"], int, 1900, 2100)
    if rows.get("Пробег"):
        out["mileage"] = to_number(rows["Пробег"].replace("км", ""))
    if rows.get("Комплектация"):
        out["modification"] = rows["Комплектация"]
    date = soup.find(class_="CardHead__creationDate")
    if date:
        out["published_at"] = parse_relative_date(_text(date))
    vin = _text(soup.find(class_=_cls("CardVinReport2__vin")))
    if vin and "*" not in vin and len(vin) == 17:
        out["vin"] = vin
    owner = soup.find(class_="CardOwner") or soup.find(class_=_cls("CardSellerNamePlace2"))
    if owner:
        rating = owner.find(class_=_cls("BadgeXRating")) or owner.find(class_=_cls("IksPill"))
        if rating:
            out["seller_rating"] = to_number(_text(rating), float, 0, 5)
        region = owner.find(class_="MetroListPlace__regionName")
        if region:
            out["city"] = _clean_city(_text(region))
    title = soup.find("h1", class_="CardHead__title")
    if title:
        out["title"] = _text(title)
    return out
