"""Мониторинг и экспорт (сценарии 11–18)."""
import csv
import io

import pytest
import requests
from openpyxl import load_workbook

from database.db import Database
from parser.source import AutoruApiSource
from services import exporter
from services.filters import SearchFilters
from services.monitoring import MonitorScheduler, MonitorService
from tests.conftest import FakeResponse, load

FILTERS = SearchFilters(category="cars", mark="BMW", region="Москва", limit=300)


@pytest.fixture
def service(db, api):
    return MonitorService(db, source_factory=lambda: api)


def add_new_listing(session):
    """На площадке появилось новое объявление (на первой странице)."""
    page = load("user_offers_cars_page1")
    page["offers"].insert(0, load("user_offers_cars_new")["offers"][0])
    session.routes[("/user/offers/cars", 1)] = FakeResponse(200, page)


# 11. Сохранение мониторинга
def test_save_monitor(service, db):
    mid = service.create("BMW Москва", FILTERS, 15)
    m = db.get_monitor(mid)
    assert m.name == "BMW Москва" and m.is_active and m.filters == FILTERS


def test_interval_not_below_minimum(service, db):
    mid = service.create("x", FILTERS, 1)
    assert db.get_monitor(mid).interval_minutes == 15


def test_invalid_monitor_rejected(service):
    with pytest.raises(ValueError):
        service.create("x", SearchFilters(price_min=10, price_max=1), 15)
    with pytest.raises(ValueError):
        service.create("  ", FILTERS, 15)


# 12–13. Обнаружение нового и защита от дубликатов
def test_detects_new_offer_once(service, db, session):
    mid = service.create("BMW Москва", FILTERS, 30)
    first = service.run_check(mid)
    assert first.status == "baseline" and first.new_count == 0 and first.matched > 0
    assert db.new_offers() == []

    assert service.run_check(mid).new_count == 0  # ничего не изменилось

    add_new_listing(session)
    r = service.run_check(mid)
    assert r.status == "ok" and r.new_count == 1
    new = db.new_offers()
    assert [o["id"] for o in new] == ["1108-aa08"]
    assert new[0]["published_at"] == "2025-11-30 10:53" and new[0]["detected_at"]  # даты раздельно

    assert service.run_check(mid).new_count == 0  # повторно не попадает
    assert len(db.new_offers()) == 1


def test_notify_first_marks_everything_new(service, db):
    mid = service.create("all", FILTERS, 30, notify_first=True)
    r = service.run_check(mid)
    assert r.new_count == r.matched > 0


def test_viewed_and_dismiss(service, db, session):
    mid = service.create("m", FILTERS, 30)
    service.run_check(mid)
    add_new_listing(session)
    service.run_check(mid)
    db.mark_viewed(mid, "1108-aa08")
    assert db.new_offers(include_viewed=False) == []
    db.dismiss(mid, "1108-aa08")
    assert db.new_offers() == []
    assert service.run_check(mid).new_count == 0           # удалённое не возвращается
    assert "1108-aa08" in {o["id"] for o in db.history(mid)}  # но есть в истории


# 14. Остановка и возобновление
def test_pause_resume_and_delete(service, db):
    mid = service.create("m", FILTERS, 15)
    sched = MonitorScheduler(service)
    sched.start()
    try:
        assert sched.next_run(mid) is not None
        db.set_active(mid, False)
        sched.sync()
        assert sched.next_run(mid) is None
        db.set_active(mid, True)
        sched.sync()
        assert sched.next_run(mid) is not None
        db.delete_monitor(mid)
        sched.sync()
        assert sched.next_run(mid) is None and db.get_monitor(mid) is None
    finally:
        sched.shutdown()


# 15. Состояние после перезапуска
def test_state_survives_restart(tmp_path, api, session):
    path = tmp_path / "state.db"
    db1 = Database(path)
    s1 = MonitorService(db1, lambda: api)
    active = s1.create("active", FILTERS, 60)
    paused = s1.create("paused", FILTERS, 60)
    db1.set_active(paused, False)
    s1.run_check(active)
    known = db1.known_ids(active)
    db1.close()

    db2 = Database(path)  # «перезапуск»
    s2 = MonitorService(db2, lambda: api)
    assert db2.known_ids(active) == known and db2.get_monitor(active).baseline_done
    sched = MonitorScheduler(s2)
    sched.start()
    try:
        assert sched.next_run(active) is not None and sched.next_run(paused) is None
    finally:
        sched.shutdown()
    assert s2.run_check(active).new_count == 0  # старые не становятся новыми
    db2.close()


# 18. Источник недоступен — нет фиктивных новых объявлений
def test_source_down_creates_nothing(service, db, session):
    mid = service.create("m", FILTERS, 15)
    service.run_check(mid)
    before = len(db.history(mid))
    session.fail = [requests.ConnectionError("down")] * 2
    r = service.run_check(mid)
    assert r.status == "error" and "соединения" in r.error
    assert len(db.history(mid)) == before and db.new_offers() == []
    m = db.get_monitor(mid)
    assert m.last_status == "error" and m.is_active
    assert db.list_checks(mid)[0]["status"] == "error"


def test_source_not_configured_is_error(db):
    service = MonitorService(db, lambda: AutoruApiSource(token=""))
    mid = service.create("m", FILTERS, 15)
    r = service.run_check(mid)
    assert r.status == "error" and "AUTORU_API_TOKEN" in r.error


# 16–17. Экспорт
def offers_for_export(api):
    from parser.collector import collect
    rows = collect(api, SearchFilters()).offers
    assert rows
    return rows


def test_export_excel(api):
    rows = offers_for_export(api)
    wb = load_workbook(io.BytesIO(exporter.to_excel_bytes(rows)))
    ws = wb.active
    headers = [c.value for c in ws[1]]
    assert headers == [h for _, h in exporter.EXPORT_COLUMNS]
    assert ws.max_row == len(rows) + 1
    first = dict(zip(headers, [c.value for c in ws[2]]))
    assert first["ID объявления"] == rows[0]["id"] and first["Цена, ₽"] == rows[0]["price"]
    assert first["Двигатель"] == "Бензин, 2.0 л, 249 л.с."
    link = ws.cell(row=2, column=headers.index("Ссылка на объявление") + 1)
    assert link.hyperlink.target.startswith("https://auto.ru/")
    unrated = next(i for i, o in enumerate(rows) if o["seller_rating"] is None)
    assert ws.cell(row=unrated + 2, column=headers.index("Рейтинг продавца") + 1).value == "Нет данных"


def test_export_csv(api):
    rows = offers_for_export(api)
    data = exporter.to_csv_bytes(rows)
    assert data.startswith(b"\xef\xbb\xbf")  # BOM для Excel
    text = data.decode("utf-8-sig")
    parsed = list(csv.reader(io.StringIO(text), delimiter=";"))
    assert parsed[0] == [h for _, h in exporter.EXPORT_COLUMNS]
    assert len(parsed) == len(rows) + 1 and all(len(r) == len(parsed[0]) for r in parsed)
    assert "Санкт-Петербург" in text and "Нет данных" in text
    broken_price = next(r for r in parsed if r[0] == "1106-aa06")
    assert broken_price[5] == ""  # пустая цена → пустая ячейка, без «nan»


def test_export_new_and_monitor(service, db, session):
    mid = service.create("m", FILTERS, 30)
    service.run_check(mid)
    add_new_listing(session)
    service.run_check(mid)
    new_csv = exporter.to_csv_bytes(db.new_offers()).decode("utf-8-sig").splitlines()
    assert len(new_csv) == 2 and new_csv[1].startswith("1108-aa08")
    hist = db.history(mid)
    wb = load_workbook(io.BytesIO(exporter.to_excel_bytes(hist)))
    assert wb.active.max_row == len(hist) + 1
    headers = [c.value for c in wb.active[1]]
    assert all(wb.active.cell(row=r, column=headers.index("Дата обнаружения") + 1).value
               for r in range(2, wb.active.max_row + 1))
