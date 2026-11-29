"""Сбор, нормализация и фильтры (сценарии 1–10, 18)."""
import pytest
import requests

from parser.collector import collect
from parser.normalizer import normalize_offer, to_number
from parser.source import ProviderSource, SourceAuthError, SourceNotConfigured, SourceUnavailable
from services.filters import SearchFilters
from tests.conftest import FakeResponse, load


def ids(result):
    return sorted(o["id"] for o in result.offers)


# 1. Легковые: пагинация, дубликат и битое объявление не ломают сбор
def test_cars_search_paginates_dedupes_and_skips_broken(api, session):
    r = collect(api, SearchFilters(category="cars", limit=100))
    assert r.status == "done"
    assert r.pages == 2
    assert r.received == 7            # 5 + 2 новых (дубликат отброшен)
    assert r.skipped == 1             # объявление без ID
    assert len(set(ids(r))) == len(ids(r))
    assert session.calls[0][2]["x-authorization"] == "test-token"
    assert session.calls[0][2]["x-session-id"] == "sess"


# 2. Мотоциклы
def test_moto_search(api):
    r = collect(api, SearchFilters(category="moto"))
    assert ids(r) == ["2201-mm01"]
    o = r.offers[0]
    assert (o["mark"], o["model"], o["category"]) == ("Yamaha", "MT-09", "moto")
    assert o["engine_volume"] == 0.9 and o["power"] == 119


# 3. Марка и модель (в т.ч. модификация «530i» внутри модели «5 серии»)
def test_mark_and_model(api):
    assert all(o["mark"] == "BMW" for o in collect(api, SearchFilters(mark="BMW")).offers)
    r = collect(api, SearchFilters(mark="BMW", model="530i"))
    assert "1103-aa03" not in ids(r)  # 520d
    assert "1101-aa01" in ids(r)
    assert ids(collect(api, SearchFilters(mark="toyota", model="Camry"))) == ["1104-aa04"]


def test_catalog_marks_and_models(api):
    assert [m["id"] for m in api.get_marks("cars")] == ["BMW", "TOYOTA"]
    assert [m["name"] for m in api.get_models("cars", "BMW")] == ["3 серии", "5 серии", "X5"]


# 4. Цена; цена передаётся в API документированными параметрами
def test_price_filter(api, session):
    r = collect(api, SearchFilters(price_min=3_000_000, price_max=5_000_000))
    assert all(3_000_000 <= o["price"] <= 5_000_000 for o in r.offers)
    assert "1106-aa06" not in ids(r)  # некорректная цена → None → не проходит диапазон
    assert session.calls[0][1]["price_from"] == 3_000_000 and session.calls[0][1]["price_to"] == 5_000_000


# 5–6. Год и пробег
def test_year_and_mileage(api):
    r = collect(api, SearchFilters(year_min=2018, year_max=2025, mileage_min=0, mileage_max=150_000))
    assert r.offers and all(2018 <= o["year"] <= 2025 and o["mileage"] <= 150_000 for o in r.offers)
    assert "1103-aa03" not in ids(r)


# 7–8. Рейтинг и отзывы продавца + режимы обработки «нет рейтинга»
def test_seller_rating_modes(api):
    show = collect(api, SearchFilters(rating_min=4.5, rating_max=5.0, reviews_min=3, rating_mode="show"))
    assert "1104-aa04" not in ids(show)              # рейтинг 3.9
    assert "1103-aa03" in ids(show)                  # без рейтинга — показывается
    exclude = collect(api, SearchFilters(rating_min=4.5, reviews_min=3, rating_mode="exclude"))
    assert ids(exclude) == ["1101-aa01", "1102-aa02", "1105-aa05", "1107-aa07"]
    only = collect(api, SearchFilters(rating_mode="only"))
    assert all(o["seller_rating"] is not None for o in only.offers)
    few_reviews = collect(api, SearchFilters(reviews_max=5, rating_mode="exclude"))
    assert ids(few_reviews) == ["1104-aa04", "1107-aa07"]


def test_car_rating_is_not_seller_rating():
    o = normalize_offer(load("user_offers_cars_page1")["offers"][2])  # у модели rating=4.9
    assert o["seller_rating"] is None and o["seller_reviews"] is None
    dealer = normalize_offer(load("user_offers_cars_page1")["offers"][1])
    assert (dealer["seller_rating"], dealer["seller_reviews"], dealer["seller_name"]) == (4.6, 340, "Автодом BMW")


# 9. Регион
def test_region(api):
    r = collect(api, SearchFilters(region="Москва"))
    assert "1103-aa03" not in ids(r)          # Санкт-Петербург
    assert "1107-aa07" not in ids(r)          # Московская область / Химки
    assert r.offers and all(o["region"] == "Москва" for o in r.offers)
    r2 = collect(api, SearchFilters(region="Химки"))  # поиск и по городу
    assert ids(r2) == ["1107-aa07"]


# 10. Лимит
def test_limit(api, session):
    r = collect(api, SearchFilters(limit=3))
    assert len(r.offers) == 3
    assert len(session.calls) == 1  # вторая страница не нужна


def test_seller_type(api):
    r = collect(api, SearchFilters(seller_type="dealer"))
    assert ids(r) == ["1102-aa02", "1105-aa05"]


def test_normalizer_fields():
    o = normalize_offer(load("user_offers_cars_page1")["offers"][0])
    assert o["id"] == "1101-aa01"
    assert o["title"] == "BMW 5 серии 530i xDrive 2.0 AT (249 л.с.), 2020"
    assert o["old_price"] == 4_100_000
    assert o["engine_type"] == "Бензин" and o["transmission"] == "Автомат" and o["drive"] == "Полный"
    assert o["body_type"] == "Седан" and o["engine_volume"] == 2.0
    assert o["photos"][0] == "https://avatars.mds.yandex.net/1101/1200x900"
    assert o["published_at"] == "2025-11-24 16:00"
    assert o["vin"] == "WBAJA51020B000001"
    hidden = normalize_offer(load("user_offers_cars_page1")["offers"][3])
    assert hidden["vin"] is None  # частично скрытый VIN не сохраняем


def test_to_number_validation():
    assert to_number("3 900 000 ₽") == 3_900_000
    assert to_number("abc") is None and to_number(-5) is None and to_number(True) is None
    assert to_number("4,7", float, 0, 5) == 4.7 and to_number(7, float, 0, 5) is None


def test_filters_validation():
    assert SearchFilters(price_min=5, price_max=1).validate()
    assert SearchFilters(rating_max=6).validate()
    assert not SearchFilters(price_min=1, price_max=5).validate()


# 18. Недоступность источника
def test_source_unavailable_timeout(api, session):
    session.fail = [requests.Timeout("t"), requests.Timeout("t")]
    r = collect(api, SearchFilters())
    assert r.status == "error" and "не ответил" in r.error and not r.offers


def test_source_5xx_then_recovers(api, session):
    session.fail = [FakeResponse(503, None)]
    assert collect(api, SearchFilters(limit=2)).status == "done"


def test_source_429_exhausts_retries(api, session):
    session.fail = [FakeResponse(429, None, {"Retry-After": "1"})] * 2
    with pytest.raises(SourceUnavailable):
        api.fetch_page(SearchFilters(), 1, 50)


def test_auth_error(api, session):
    session.fail = [FakeResponse(401, {"error": "NO_AUTH"})]
    with pytest.raises(SourceAuthError):
        api.fetch_page(SearchFilters(), 1, 50)


def test_partial_result_kept_when_second_page_fails(api, session):
    session.routes[("/user/offers/cars", 2)] = requests.ConnectionError("down")
    r = collect(api, SearchFilters())
    assert r.status == "partial" and len(r.offers) == 5


def test_not_configured():
    from parser.source import AutoruApiSource
    with pytest.raises(SourceNotConfigured):
        AutoruApiSource(token="").fetch_page(SearchFilters(), 1, 10)


def test_provider_source(session):
    session.routes = {("/offers", None): FakeResponse(200, load("user_offers_moto")["offers"])}
    p = ProviderSource(url="https://provider.test/offers", token="t", session=session, min_interval=0)
    r = collect(p, SearchFilters(category="moto", mark="YAMAHA", year_min=2019))
    assert ids(r) == ["2201-mm01"]
    url, params, headers = session.calls[0]
    assert params["mark"] == "YAMAHA" and params["year_from"] == 2019 and headers["Authorization"] == "Bearer t"
