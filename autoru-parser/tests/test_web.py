"""Парсер сайта Auto.ru (Selenium-источник) на сохранённых HTML-страницах.

Страницы в tests/fixtures/html сохранены с auto.ru 29.11.2026 (скрипты и стили вырезаны).
Браузер в тестах не запускается — FakeFetcher отдаёт сохранённый HTML.
"""
import re
from datetime import datetime
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from database.db import Database
from parser.collector import collect
from parser.source import SourceUnavailable
from parser.web_parser import (is_captcha, listing_links, parse_card, parse_listing, parse_relative_date,
                               parse_specs, price_of)
from parser.web_source import AutoruWebSource, SourceBlocked
from services.filters import SearchFilters
from services.monitoring import MonitorService

HTML = Path(__file__).parent / "fixtures" / "html"
CAPTCHA_HTML = "<html><body><form action='/checkcaptcha'>Я не робот</form></body></html>"


def page(name: str) -> str:
    return (HTML / f"{name}.html").read_text(encoding="utf-8")


class FakeFetcher:
    """URL → сохранённая страница. Неизвестный URL отдаёт пустую выдачу."""

    def __init__(self, routes: dict[str, str] | None = None):
        self.routes = routes or {}
        self.calls: list[str] = []
        self.closed = 0
        self.error: Exception | None = None

    def get(self, url: str):
        self.calls.append(url)
        if self.error:
            raise self.error
        return url, self.routes.get(url, "<html><body><h1>Пусто</h1></body></html>")

    def close(self):
        self.closed += 1


CARS = "https://auto.ru/moskva/cars/bmw/all/"
MOTO = "https://auto.ru/moskva/motorcycle/all/"
LCV = "https://auto.ru/moskva/lcv/all/"


def web(routes, **kw) -> tuple[AutoruWebSource, FakeFetcher]:
    f = FakeFetcher(routes)
    return AutoruWebSource(fetcher=f, min_interval=0, **kw), f


# --- разбор страниц ---
def test_parse_cars_listing():
    offers, failed = parse_listing(page("listing_cars_moskva_bmw"))
    assert len(offers) == 37 and failed == 0
    o = next(x for x in offers if x["id"] == "1160993782-a52b43f2")
    assert o["title"] == "BMW 3 серии 320d xDrive VI (F3x), 2015"
    assert (o["mark"], o["mark_code"], o["model_code"], o["category"]) == ("BMW", "bmw", "3er", "cars")
    assert (o["year"], o["price"], o["mileage"]) == (2015, 1_619_000, 276_409)
    assert (o["engine_type"], o["engine_volume"], o["power"]) == ("Дизель", 2.0, 184)
    assert (o["body_type"], o["drive"], o["transmission"]) == ("Седан", "Полный", "Автомат")
    assert (o["seller_type"], o["seller_rating"], o["city"]) == ("Дилер", 4.4, "Москва")
    assert o["seller_reviews"] is None  # сайт не показывает — не выдумываем
    assert o["url"] == "https://auto.ru/cars/used/sale/bmw/3er/1160993782-a52b43f2/"
    assert o["photos"] and o["photos"][0].startswith("https://")
    assert all(x["price"] and x["year"] for x in offers)


def test_new_car_group_url():
    offers, _ = parse_listing(page("listing_cars_moskva_bmw"))
    new = next(x for x in offers if x["id"] == "1160969861-dd5871bc")
    assert (new["condition"], new["mileage"], new["model_code"]) == ("Новый", 0, "x5")


def test_parse_moto_listing_private_seller_and_date():
    offers, failed = parse_listing(page("listing_moto_moskva"))
    assert len(offers) == 37 and failed == 0
    p = next(x for x in offers if x["id"] == "3763454-4b5076b7")
    assert (p["seller_type"], p["seller_name"], p["category"]) == ("Частное лицо", None, "moto")
    assert (p["year"], p["price"], p["mileage"], p["power"], p["engine_volume"]) == (2012, 498_000, 28_000, 87, 0.8)
    assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d", p["published_at"])  # «N часов назад»


def test_parse_lcv_listing_price_from():
    offers, _ = parse_listing(page("listing_lcv_moskva"))
    argo = next(x for x in offers if x["id"] == "1160614456-260225cd")
    assert argo["price"] == 2_293_300            # «от 2 293 300 ₽»
    assert argo["city"] == "Тула"                # «Тула (170 км от Москвы)»
    assert argo["body_type"] == "Промтоварный автофургон"
    assert argo["category"] == "trucks"


def test_private_seller_in_universal_layout():
    html = """<div class="ListingItemUniversal-BAZaq"><a class="Link ListingItemTitle__link"
      href="https://auto.ru/cars/used/sale/bmw/x1/1160870016-0a06fb82/">BMW X1 18i I (E84)</a>
      <div class="ListingItemUniversalCondition-jdGR4"><div>2011</div><div>248&nbsp;637&nbsp;км</div></div>
      <div class="ListingItemUniversalPrice__title-vqOQR"><div>1&nbsp;030&nbsp;000&nbsp;₽</div></div>
      <div class="ListingItemUniversalSeller-pvruk"><span class="ListingItemUniversalSeller__sellerName-yfkH4">Mramazanov</span>
      <span class="MetroListPlace__regionName">Москва</span></div></div>"""
    [o], _ = parse_listing(html)
    assert (o["seller_type"], o["seller_name"], o["seller_rating"]) == ("Частное лицо", "Mramazanov", None)
    assert (o["year"], o["mileage"], o["price"], o["model"]) == (2011, 248_637, 1_030_000, "X1")


def test_parse_card_seller_rating_not_model_rating():
    html = page("card_cars")
    assert "Рейтинг модели" in html  # на странице есть рейтинг модели 4.8
    d = parse_card(html)
    assert d["seller_rating"] == 4.4  # а берём рейтинг дилера
    assert (d["owners"], d["condition"], d["published_at"]) == (3, "Не требует ремонта", "2026-11-28")
    assert "vin" not in d  # VIN на сайте скрыт звёздочками


def test_listing_links_only_paths():
    links = listing_links(page("listing_cars_moskva_bmw"), "moskva", "cars", "bmw")
    assert ("5er", "5 серии") in links and ("x5", "X5") in links


def test_helpers():
    now = datetime(2026, 11, 29, 12, 0)
    assert parse_relative_date("23 ноября", now) == "2026-11-23"
    assert parse_relative_date("3 декабря", now) == "2025-12-03"
    assert parse_relative_date("17 часов назад", now) == "2026-11-28 19:00"
    assert parse_relative_date("вчера", now) == "2026-11-28"
    assert parse_relative_date("непонятно", now) is None
    assert price_of("от 2\xa0293\xa0300\xa0₽") == 2_293_300 and price_of("Цена по запросу") is None
    s = parse_specs(["Газель Next", "2.7 л / 150 л.с. / Дизель"])
    assert s["body_type"] == "Газель Next" and s["engine_type"] == "Дизель"
    assert is_captcha(CAPTCHA_HTML) and not is_captcha(page("listing_moto_moskva"))


# --- источник целиком ---
def test_web_search_respects_robots_and_expands_models():
    src, f = web({CARS: page("listing_cars_moskva_bmw")})
    r = collect(src, SearchFilters(mark="BMW", region="Москва", limit=500))
    assert r.status == "done" and len(r.offers) == 37
    assert all("?" not in u for u in f.calls)                       # robots.txt: без параметров
    assert f.calls[0] == CARS
    assert "https://auto.ru/moskva/cars/bmw/5er/all/" in f.calls    # обход разделов моделей
    assert f.closed == 1                                            # браузер закрыт
    assert all(o["region"] == "Москва" for o in r.offers)


def test_web_model_resolves_to_model_page():
    src, f = web({CARS: page("listing_cars_moskva_bmw")})
    collect(src, SearchFilters(mark="BMW", model="5 серии", region="Москва", limit=500))
    assert f.calls == [CARS, "https://auto.ru/moskva/cars/bmw/5er/all/"]


def test_web_filters_and_limit():
    src, f = web({CARS: page("listing_cars_moskva_bmw")})
    r = collect(src, SearchFilters(mark="BMW", region="Москва", price_min=2_000_000, price_max=5_000_000,
                                   year_min=2018, mileage_max=150_000, limit=3))
    assert len(r.offers) == 3 and len(f.calls) == 1
    assert all(2_000_000 <= o["price"] <= 5_000_000 and o["year"] >= 2018 and o["mileage"] <= 150_000
               for o in r.offers)


def test_web_moto_and_trucks_paths():
    src, f = web({MOTO: page("listing_moto_moskva")})
    r = collect(src, SearchFilters(category="moto", region="Москва", limit=10))
    assert f.calls[0] == MOTO and len(r.offers) == 10
    src, f = web({LCV: page("listing_lcv_moskva")})
    r = collect(src, SearchFilters(category="trucks", region="Москва", seller_type="private", limit=50))
    assert f.calls[0] == LCV and r.offers and all(o["seller_type"] == "Частное лицо" for o in r.offers)


def test_web_region_outside_dictionary_searches_russia():
    src, f = web({})
    collect(src, SearchFilters(mark="BMW", region="Казань", limit=5))
    assert f.calls[0] == "https://auto.ru/rossiya/cars/bmw/all/"


def test_web_fetch_details():
    first = "https://auto.ru/cars/used/sale/bmw/3er/1160993782-a52b43f2/"
    src, f = web({CARS: page("listing_cars_moskva_bmw"), first: page("card_cars")})
    r = collect(src, SearchFilters(mark="BMW", region="Москва", owners_max=3, limit=1))
    assert f.calls == [CARS, first]
    assert r.offers[0]["owners"] == 3 and r.offers[0]["published_at"] == "2026-11-28"


def test_web_captcha_stops_without_fake_data():
    src, f = web({CARS: CAPTCHA_HTML})
    r = collect(src, SearchFilters(mark="BMW", region="Москва"))
    assert r.status == "error" and "не робот" in r.error and not r.offers
    assert f.closed == 1


def test_web_browser_error():
    src, f = web({})
    f.error = SourceUnavailable("Страница не загрузилась за 30 с")
    r = collect(src, SearchFilters())
    assert r.status == "error" and "не загрузилась" in r.error


def test_web_monitoring_detects_new_offer(tmp_path):
    full = page("listing_moto_moskva")
    soup = BeautifulSoup(full, "lxml")
    newest = soup.find("a", href=re.compile("1160994576-41c02a35")).find_parent("div", class_="ListingItem")
    newest.decompose()
    routes = {MOTO: str(soup)}
    fetcher = FakeFetcher(routes)
    db = Database(tmp_path / "m.db")
    service = MonitorService(db, lambda: AutoruWebSource(fetcher=fetcher, min_interval=0))
    mid = service.create("Мото Москва", SearchFilters(category="moto", region="Москва", limit=36), 15)
    assert service.run_check(mid).status == "baseline"
    routes[MOTO] = full  # на сайте появилось новое объявление
    r = service.run_check(mid)
    assert r.new_count == 1 and [o["id"] for o in db.new_offers()] == ["1160994576-41c02a35"]
    assert service.run_check(mid).new_count == 0
    fetcher.routes[MOTO] = CAPTCHA_HTML
    assert service.run_check(mid).status == "error" and len(db.new_offers()) == 1
    db.close()


def test_blocked_is_unavailable():
    assert issubclass(SourceBlocked, SourceUnavailable)


@pytest.mark.skipif("not config.getoption('--live')", reason="живой запрос к auto.ru: pytest --live")
def test_live_selenium_smoke():
    from parser.web_source import SeleniumFetcher
    src = AutoruWebSource(fetcher=SeleniumFetcher(headless=True, captcha_wait=0))
    r = collect(src, SearchFilters(category="cars", mark="BMW", region="Москва", limit=5))
    assert r.status == "done" and len(r.offers) == 5
