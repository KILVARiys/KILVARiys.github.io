"""Auto.ru Parser — интерфейс Streamlit.  Запуск: streamlit run app.py"""
from __future__ import annotations

import threading
import time
from datetime import datetime
from typing import Any

import pandas as pd
import streamlit as st

import config
from database.db import Database
from parser.collector import CollectResult, collect
from parser.normalizer import BODY_TYPES, ENGINE_TYPES, TRANSMISSIONS
from parser.source import SourceError, get_source
from services import exporter
from services.filters import CATEGORIES, RATING_MODES, SELLER_TYPES, SearchFilters
from services.monitoring import MonitorScheduler, MonitorService

config.setup_logging()
st.set_page_config(page_title="Auto.ru Parser", page_icon="🚗", layout="wide")

st.markdown("""
<style>
.block-container {padding-top: 2rem;}
.new-badge {background:#16a34a;color:#fff;border-radius:6px;padding:2px 8px;font-size:.75rem;font-weight:600;}
.seen-badge {background:#e5e7eb;color:#374151;border-radius:6px;padding:2px 8px;font-size:.75rem;}
.price {font-size:1.25rem;font-weight:700;}
</style>
""", unsafe_allow_html=True)


# ---------------------------------------------------------------- ресурсы ---
@st.cache_resource
def get_services() -> tuple[Database, MonitorService, MonitorScheduler]:
    db = Database()
    service = MonitorService(db)
    scheduler = MonitorScheduler(service)
    scheduler.start()  # восстанавливает активные мониторинги из БД
    return db, service, scheduler


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def load_marks(category: str) -> list[dict[str, str]]:
    try:
        return get_source().get_marks(category)
    except SourceError:
        return []


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def load_models(category: str, mark_id: str) -> list[dict[str, str]]:
    try:
        return get_source().get_models(category, mark_id)
    except SourceError:
        return []


db, monitor_service, scheduler = get_services()
try:
    source = get_source()
    source_error = None
except SourceError as exc:
    source, source_error = None, str(exc)


# ---------------------------------------------------------- фоновый поиск ---
class SearchJob:
    def __init__(self, filters: SearchFilters):
        self.filters = filters
        self.stop_event = threading.Event()
        self.progress: dict[str, Any] = {"message": "Запуск…", "matched": 0, "received": 0, "limit": filters.limit}
        self.result: CollectResult | None = None
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        try:
            self.result = collect(get_source(), self.filters, self.stop_event, self.progress.update)
        except SourceError as exc:
            self.result = CollectResult(status="error", error=str(exc))

    @property
    def running(self) -> bool:
        return self.thread.is_alive()


ss = st.session_state
ss.setdefault("job", None)
ss.setdefault("results", [])
ss.setdefault("last_result", None)

FILTER_KEYS = ["f_category", "f_mark", "f_mark_text", "f_model", "f_model_text", "f_price_min", "f_price_max",
               "f_year_min", "f_year_max", "f_mileage_min", "f_mileage_max", "f_rating_min", "f_rating_max",
               "f_reviews_min", "f_reviews_max", "f_region", "f_seller_type", "f_body", "f_engine", "f_gear",
               "f_owners", "f_limit", "f_rating_mode", "f_details"]


def clear_filters() -> None:
    for key in FILTER_KEYS:
        ss.pop(key, None)


def fmt_num(v: Any, suffix: str = "") -> str:
    return f"{v:,.0f}".replace(",", " ") + suffix if isinstance(v, (int, float)) else config.NO_DATA


def fmt_rating(o: dict) -> str:
    if o.get("seller_rating") is None:
        return config.NO_DATA
    reviews = o.get("seller_reviews")
    return f"★ {o['seller_rating']:.1f}" + (f" ({reviews} отз.)" if reviews is not None else "")


# ------------------------------------------------------------ боковая панель ---
def sidebar_filters() -> SearchFilters:
    sb = st.sidebar
    sb.header("Фильтры поиска")
    category = sb.selectbox("Категория транспорта", list(CATEGORIES), format_func=CATEGORIES.get, key="f_category")

    marks = load_marks(category) if source is not None and source.capabilities.catalog and source.is_configured() else []
    if marks:
        names = {m["id"]: m["name"] for m in marks}
        mark_id = sb.selectbox("Марка", [""] + list(names), format_func=lambda x: names.get(x, "Любая"), key="f_mark")
        mark = mark_id
        models = load_models(category, mark_id) if mark_id else []
        if models:
            mnames = {m["id"]: m["name"] for m in models}
            model = sb.selectbox("Модель", [""] + list(mnames), format_func=lambda x: mnames.get(x, "Любая"),
                                 key="f_model")
        else:
            model = sb.text_input("Модель", key="f_model_text", placeholder="например, 5 серии или 530i")
    else:
        mark = sb.text_input("Марка", key="f_mark_text", placeholder="например, BMW")
        model = sb.text_input("Модель", key="f_model_text", placeholder="например, 530i")

    c1, c2 = sb.columns(2)
    price_min = c1.number_input("Цена от, ₽", min_value=0, step=100_000, value=None, key="f_price_min")
    price_max = c2.number_input("Цена до, ₽", min_value=0, step=100_000, value=None, key="f_price_max")
    year_min = c1.number_input("Год от", min_value=1950, max_value=2100, value=None, key="f_year_min")
    year_max = c2.number_input("Год до", min_value=1950, max_value=2100, value=None, key="f_year_max")
    mileage_min = c1.number_input("Пробег от, км", min_value=0, step=10_000, value=None, key="f_mileage_min")
    mileage_max = c2.number_input("Пробег до, км", min_value=0, step=10_000, value=None, key="f_mileage_max")
    rating_min = c1.number_input("Рейтинг от", 0.0, 5.0, value=None, step=0.1, key="f_rating_min")
    rating_max = c2.number_input("Рейтинг до", 0.0, 5.0, value=None, step=0.1, key="f_rating_max")
    reviews_min = c1.number_input("Отзывов от", min_value=0, value=None, key="f_reviews_min")
    reviews_max = c2.number_input("Отзывов до", min_value=0, value=None, key="f_reviews_max")
    rating_mode = sb.radio("Объявления без рейтинга продавца", list(RATING_MODES), format_func=RATING_MODES.get,
                           key="f_rating_mode")
    region = sb.text_input("Регион или город", key="f_region", placeholder="например, Москва")
    seller_type = sb.selectbox("Тип продавца", list(SELLER_TYPES), format_func=SELLER_TYPES.get, key="f_seller_type")

    with sb.expander("Дополнительно"):
        body = st.selectbox("Тип кузова", [""] + sorted(set(BODY_TYPES.values())),
                            format_func=lambda x: x or "Любой", key="f_body")
        engine = st.selectbox("Тип двигателя", [""] + sorted(set(ENGINE_TYPES.values())),
                              format_func=lambda x: x or "Любой", key="f_engine")
        gear = st.selectbox("Коробка передач", [""] + sorted(set(TRANSMISSIONS.values())),
                            format_func=lambda x: x or "Любая", key="f_gear")
        owners = st.number_input("Владельцев не более", min_value=1, max_value=20, value=None, key="f_owners",
                                 help="Число владельцев есть только на странице объявления — включит загрузку карточек.")
    details = sb.checkbox("Загружать карточки объявлений", key="f_details",
                          help="Владельцы, состояние, дата публикации, VIN. Каждая карточка — отдельная страница, "
                               "поэтому поиск заметно медленнее.")
    limit = sb.number_input("Количество объявлений", min_value=1, max_value=2000, value=100, step=50, key="f_limit")
    sb.button("Очистить фильтры", on_click=clear_filters, width="stretch")

    return SearchFilters(
        category=category, mark=mark or "", model=model or "",
        price_min=price_min, price_max=price_max, year_min=year_min, year_max=year_max,
        mileage_min=mileage_min, mileage_max=mileage_max, rating_min=rating_min, rating_max=rating_max,
        reviews_min=reviews_min, reviews_max=reviews_max, region=region or "", seller_type=seller_type,
        body_type=body, engine_type=engine, transmission=gear, owners_max=owners,
        rating_mode=rating_mode, limit=int(limit), fetch_details=bool(details),
    )


filters = sidebar_filters()

st.title("🚗 Auto.ru Parser")
tabs = st.tabs(["🔎 Поиск автомобилей", "📋 Результаты поиска", "📡 Мониторинг",
                "🆕 Новые объявления", "🗂 История"])


# --------------------------------------------------------------- 1. Поиск ---
def source_panel() -> None:
    if source is None:
        st.error(source_error)
        return
    with st.container(border=True):
        st.markdown(f"**Источник данных:** {source.title} (`DATA_SOURCE={source.name}`)")
        if not source.is_configured():
            st.warning("Источник не настроен. " + source.config_hint())
        if source.capabilities.note:
            st.caption(source.capabilities.note)


@st.fragment(run_every=1)
def search_progress() -> None:
    job: SearchJob | None = ss.job
    if job is None:
        return
    p = job.progress
    total = max(1, p.get("limit", 1))
    st.progress(min(1.0, p.get("matched", 0) / total),
                text=f"{p.get('message', '')} · получено {p.get('received', 0)}, подходит {p.get('matched', 0)}")
    if not job.running:
        ss.last_result = job.result
        ss.results = job.result.offers if job.result else []
        ss.job = None
        st.rerun(scope="app")


with tabs[0]:
    source_panel()
    errors = filters.validate()
    for e in errors:
        st.error(e)
    running = ss.job is not None and ss.job.running
    b1, b2, b3 = st.columns(3)
    if b1.button("▶ Начать поиск", type="primary", disabled=running or bool(errors) or source is None,
                 width="stretch"):
        job = SearchJob(filters)
        ss.job = job
        job.thread.start()
        st.rerun()
    if b2.button("⏹ Остановить поиск", disabled=not running, width="stretch"):
        ss.job.stop_event.set()
    b3.button("🧹 Очистить фильтры", on_click=clear_filters, width="stretch", key="clear2")

    search_progress()

    res: CollectResult | None = ss.last_result
    known = db.all_known_ids()
    offers = ss.results
    status_text = {"done": "✅ Завершено", "stopped": "⏸ Остановлено", "partial": "⚠️ Частично (ошибка источника)",
                   "error": "❌ Ошибка", "running": "⏳ Выполняется"}
    status_now = status_text.get(res.status, "—") if res else ("⏳ Выполняется" if running else "Ожидание")
    st.markdown(f"**Статус парсера:** {status_now}")
    m = st.columns(3)
    m[0].metric("Получено объявлений", res.received if res else 0)
    m[1].metric("Прошли фильтрацию", len(offers))
    m[2].metric("Новых (не встречались ранее)", sum(1 for o in offers if o["id"] not in known))
    m = st.columns(3)
    m[0].metric("Уникальных продавцов", res.unique_sellers if res and offers else 0)
    m[1].metric("Время поиска, с", f"{res.elapsed:.1f}" if res else "—")
    m[2].metric("Страниц загружено", res.pages if res else 0)
    if res and res.error:
        st.error(f"Источник данных: {res.error}")
    if res and res.skipped:
        st.info(f"Не удалось обработать объявлений: {res.skipped} (подробности в logs/app.log)")


# ----------------------------------------------------------- 2. Результаты ---
SORTS = {"Цена": "price", "Год выпуска": "year", "Пробег": "mileage", "Рейтинг продавца": "seller_rating",
         "Дата публикации": "published_at"}


def offers_table(rows: list[dict], extra: dict[str, str] | None = None) -> pd.DataFrame:
    data = []
    for o in rows:
        item = {
            "Фото": (o.get("photos") or [None])[0],
            "Название": o.get("title"),
            "Цена": fmt_num(o.get("price"), " ₽"),
            "Год": o.get("year"),
            "Пробег": fmt_num(o.get("mileage"), " км"),
            "Регион": ", ".join(x for x in (o.get("region"), o.get("city")) if x) or config.NO_DATA,
            "Продавец": o.get("seller_name") or config.NO_DATA,
            "Тип продавца": o.get("seller_type") or config.NO_DATA,
            "Рейтинг продавца": fmt_rating(o),
            "Опубликовано": o.get("published_at") or config.NO_DATA,
        }
        for key, title in (extra or {}).items():
            item[title] = o.get(key)
        item["Ссылка"] = o.get("url")
        data.append(item)
    return pd.DataFrame(data)


TABLE_CONFIG = {
    "Фото": st.column_config.ImageColumn("Фото", width="small"),
    "Ссылка": st.column_config.LinkColumn("Ссылка", display_text="Открыть на Auto.ru"),
    "Год": st.column_config.NumberColumn("Год", format="%d"),
}


def offer_card(o: dict) -> None:
    with st.container(border=True):
        st.subheader(o.get("title") or o["id"])
        photos = o.get("photos") or []
        if photos:
            st.image(photos[:6], width=220)
        price = fmt_num(o.get("price"), " ₽")
        old = f" ~~{fmt_num(o['old_price'], ' ₽')}~~" if o.get("old_price") else ""
        st.markdown(f"<span class='price'>{price}</span>{old}", unsafe_allow_html=True)
        details = {
            "ID": o["id"], "Марка": o.get("mark"), "Модель": o.get("model"), "Модификация": o.get("modification"),
            "Год": o.get("year"), "Пробег": fmt_num(o.get("mileage"), " км"), "Кузов": o.get("body_type"),
            "Двигатель": exporter.engine_label(o), "Коробка": o.get("transmission"), "Привод": o.get("drive"),
            "Владельцев": o.get("owners"), "Регион": o.get("region"), "Город": o.get("city"),
            "Состояние": o.get("condition"), "VIN": o.get("vin"), "Дата публикации": o.get("published_at"),
            "Продавец": o.get("seller_name"), "Тип продавца": o.get("seller_type"),
            "Рейтинг продавца": fmt_rating(o),
            "Отзывов о продавце": o.get("seller_reviews") if o.get("seller_reviews") is not None else config.NO_DATA,
        }
        st.table(pd.DataFrame({"Поле": list(details), "Значение": [
            str(v) if v not in (None, "") else config.NO_DATA for v in details.values()]}).set_index("Поле"))
        if o.get("url"):
            st.link_button("Открыть объявление на Auto.ru", o["url"])


def download_buttons(rows: list[dict], prefix: str, key: str) -> None:
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    c1, c2 = st.columns(2)
    c1.download_button("⬇ Экспорт в Excel", exporter.to_excel_bytes(rows), f"{prefix}_{stamp}.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       disabled=not rows, width="stretch", key=f"xlsx_{key}")
    c2.download_button("⬇ Экспорт в CSV", exporter.to_csv_bytes(rows), f"{prefix}_{stamp}.csv", "text/csv",
                       disabled=not rows, width="stretch", key=f"csv_{key}")


with tabs[1]:
    rows = list(ss.results)
    if not rows:
        st.info("Результатов пока нет. Задайте фильтры и нажмите «Начать поиск».")
    else:
        c1, c2, c3, c4 = st.columns([3, 2, 1, 2])
        query = c1.text_input("Поиск по результатам", placeholder="название, продавец, город…")
        sort_by = c2.selectbox("Сортировка", list(SORTS))
        desc = c3.toggle("По убыв.", value=sort_by in ("Год выпуска", "Рейтинг продавца", "Дата публикации"))
        seller_filter = c4.multiselect("Тип продавца", ["Частное лицо", "Дилер"])
        if query:
            q = query.lower()
            rows = [o for o in rows if q in " ".join(str(o.get(k) or "") for k in
                                                     ("title", "seller_name", "region", "city", "id")).lower()]
        if seller_filter:
            rows = [o for o in rows if o.get("seller_type") in seller_filter]
        key = SORTS[sort_by]
        with_val = sorted((o for o in rows if o.get(key) is not None), key=lambda o: o[key], reverse=desc)
        rows = with_val + [o for o in rows if o.get(key) is None]  # без значения — в конце
        st.caption(f"Показано {len(rows)} из {len(ss.results)}")
        st.dataframe(offers_table(rows), column_config=TABLE_CONFIG, hide_index=True, width="stretch",
                     height=min(700, 40 + 36 * len(rows)))
        download_buttons(ss.results, "autoru_results", "results")
        if rows:
            pick = st.selectbox("Карточка объявления", range(len(rows)),
                                format_func=lambda i: f"{rows[i].get('title')} · {fmt_num(rows[i].get('price'), ' ₽')}")
            offer_card(rows[pick])


# ----------------------------------------------------------- 3. Мониторинг ---
def filters_summary(f: SearchFilters) -> str:
    parts = [CATEGORIES.get(f.category, f.category)]
    if f.mark or f.model:
        parts.append(f"{f.mark} {f.model}".strip())
    if f.price_min is not None or f.price_max is not None:
        parts.append(f"цена {fmt_num(f.price_min) if f.price_min is not None else '…'}–"
                     f"{fmt_num(f.price_max) if f.price_max is not None else '…'} ₽")
    if f.year_min or f.year_max:
        parts.append(f"год {f.year_min or '…'}–{f.year_max or '…'}")
    if f.mileage_min is not None or f.mileage_max is not None:
        parts.append(f"пробег {f.mileage_min or 0}–{f.mileage_max or '…'} км")
    if f.rating_min is not None or f.rating_max is not None:
        parts.append(f"рейтинг {f.rating_min or 0}–{f.rating_max or 5}")
    if f.region:
        parts.append(f.region)
    return " · ".join(parts)


with tabs[2]:
    with st.container(border=True):
        st.markdown("#### Сохранить мониторинг")
        st.caption("Используются текущие фильтры боковой панели: " + filters_summary(filters))
        c1, c2 = st.columns([3, 2])
        mon_name = c1.text_input("Название мониторинга", placeholder="BMW 530i, Москва")
        interval_label = c2.selectbox("Интервал проверки", list(config.MONITOR_INTERVALS))
        notify_first = st.checkbox("Считать новыми уже существующие объявления при первой проверке", value=False,
                                   help="По умолчанию первая проверка только запоминает текущие объявления.")
        if st.button("💾 Сохранить мониторинг", type="primary", disabled=bool(errors)):
            try:
                mid = monitor_service.create(mon_name, filters, config.MONITOR_INTERVALS[interval_label], notify_first)
                scheduler.sync()
                with st.spinner("Первая проверка…"):
                    r = monitor_service.run_check(mid)
                if r.status == "error":
                    st.warning(f"Мониторинг сохранён, но первая проверка не удалась: {r.error}")
                else:
                    st.success(f"Мониторинг сохранён. Найдено объявлений: {r.matched}, новых: {r.new_count}")
            except ValueError as exc:
                st.error(str(exc))

    monitors = db.list_monitors()
    c1, c2 = st.columns(2)
    if c1.button("▶ Начать мониторинг (все)", disabled=not monitors, width="stretch"):
        for m in monitors:
            db.set_active(m.id, True)
        scheduler.sync()
        st.rerun()
    if c2.button("⏸ Остановить мониторинг (все)", disabled=not monitors, width="stretch"):
        for m in monitors:
            db.set_active(m.id, False)
        scheduler.sync()
        st.rerun()

    if not monitors:
        st.info("Сохранённых мониторингов нет.")
    status_icons = {"ok": "✅", "baseline": "📌 базовая проверка", "error": "❌", "partial": "⚠️", "stopped": "⏸"}
    for m in monitors:
        state = "🟢 активен" if m.is_active else "⚪ остановлен"
        with st.expander(f"{m.name} — {state} — каждые {m.interval_minutes} мин", expanded=False):
            st.caption(filters_summary(m.filters))
            nxt = scheduler.next_run(m.id)
            st.write(f"Последняя проверка: **{m.last_check_at or '—'}** "
                     f"{status_icons.get(m.last_status or '', m.last_status or '')} · "
                     f"Следующая: **{nxt.strftime('%Y-%m-%d %H:%M') if nxt else '—'}**")
            if m.last_error:
                st.error(m.last_error)
            a, b, c, d = st.columns(4)
            if a.button("🔄 Проверить сейчас", key=f"chk{m.id}", width="stretch"):
                with st.spinner("Проверка…"):
                    r = monitor_service.run_check(m.id)
                st.toast(f"Новых объявлений: {r.new_count}" if r.status != "error" else f"Ошибка: {r.error}")
                st.rerun()
            if m.is_active:
                if b.button("⏸ Остановить", key=f"stop{m.id}", width="stretch"):
                    db.set_active(m.id, False)
                    scheduler.sync()
                    st.rerun()
            elif b.button("▶ Возобновить", key=f"res{m.id}", width="stretch"):
                db.set_active(m.id, True)
                scheduler.sync()
                st.rerun()
            confirm = d.checkbox("Подтверждаю удаление", key=f"cf{m.id}")
            if c.button("🗑 Удалить", key=f"del{m.id}", disabled=not confirm, width="stretch"):
                db.delete_monitor(m.id)
                scheduler.sync()
                st.rerun()
            hist = db.history(m.id)
            st.caption(f"Обнаружено объявлений за всё время: {len(hist)}")
            download_buttons(hist, f"monitor_{m.id}", f"mon{m.id}")
            checks = db.list_checks(m.id, 10)
            if checks:
                st.dataframe(pd.DataFrame(checks)[["started_at", "status", "received", "matched", "new_count", "error"]]
                             .rename(columns={"started_at": "Время", "status": "Статус", "received": "Получено",
                                              "matched": "Подходит", "new_count": "Новых", "error": "Ошибка"}),
                             hide_index=True, width="stretch")


# ------------------------------------------------------ 4. Новые объявления ---
with tabs[3]:
    monitors = db.list_monitors()
    names = {m.id: m.name for m in monitors}
    c1, c2, c3 = st.columns([2, 1, 1])
    sel = c1.selectbox("Мониторинг", [None] + list(names), format_func=lambda x: names.get(x, "Все"), key="new_mon")
    only_unviewed = c2.toggle("Только непросмотренные", value=False)
    if c3.button("Отметить все просмотренными", width="stretch"):
        db.mark_all_viewed()
        st.rerun()
    new_rows = db.new_offers(sel, include_viewed=not only_unviewed)
    st.caption(f"Новых объявлений: {len(new_rows)} (непросмотренных: {sum(not o['is_viewed'] for o in new_rows)})")
    download_buttons(new_rows, "autoru_new", "new")
    if not new_rows:
        st.info("Новых объявлений нет. Они появятся после очередной проверки мониторинга.")
    for o in new_rows:
        with st.container(border=True):
            img, info, act = st.columns([1, 3, 1])
            if o.get("photos"):
                img.image(o["photos"][0], width="stretch")
            else:
                img.caption("Нет фото")
            badge = "<span class='seen-badge'>просмотрено</span>" if o["is_viewed"] else "<span class='new-badge'>НОВОЕ</span>"
            info.markdown(f"{badge} **{o.get('title')}**", unsafe_allow_html=True)
            info.markdown(f"<span class='price'>{fmt_num(o.get('price'), ' ₽')}</span>", unsafe_allow_html=True)
            info.write(f"{o.get('year') or '—'} г. · {fmt_num(o.get('mileage'), ' км')} · "
                       f"{', '.join(x for x in (o.get('region'), o.get('city')) if x) or config.NO_DATA}")
            info.caption(f"Продавец: {o.get('seller_name') or config.NO_DATA} · Рейтинг: {fmt_rating(o)} · "
                         f"Обнаружено: {o['detected_at']} · Опубликовано: {o.get('published_at') or config.NO_DATA} · "
                         f"Мониторинг: {o['monitor_name']}")
            if o.get("url"):
                act.link_button("Открыть", o["url"], width="stretch")
            if not o["is_viewed"] and act.button("👁 Просмотрено", key=f"v{o['monitor_id']}_{o['id']}",
                                                 width="stretch"):
                db.mark_viewed(o["monitor_id"], o["id"])
                st.rerun()
            if act.button("✖ Удалить", key=f"x{o['monitor_id']}_{o['id']}", width="stretch"):
                db.dismiss(o["monitor_id"], o["id"])
                st.rerun()


# ------------------------------------------------------------- 5. История ---
with tabs[4]:
    monitors = db.list_monitors()
    names = {m.id: m.name for m in monitors}
    sel = st.selectbox("Мониторинг", [None] + list(names), format_func=lambda x: names.get(x, "Все"), key="hist_mon")
    hist = db.history(sel)
    if not hist:
        st.info("История пуста.")
    else:
        for o in hist:
            o["_kind"] = "новое" if o["is_new"] else "базовая проверка"
        df = offers_table(hist, {"detected_at": "Обнаружено", "monitor_name": "Мониторинг", "_kind": "Тип"})
        st.dataframe(df, column_config=TABLE_CONFIG, hide_index=True, width="stretch")
        download_buttons(hist, "autoru_history", "hist")
