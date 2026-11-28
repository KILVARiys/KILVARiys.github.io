"""Wildberries Parser — интерфейс на Streamlit.

Запуск: streamlit run app.py
"""

import time

import pandas as pd
import requests
import streamlit as st

from wb_parser.categories import load_categories
from wb_parser.config import LIMIT_OPTIONS, NO_DATA, SORTS
from wb_parser.export import to_csv, to_frame, to_xlsx
from wb_parser.filters import Filters
from wb_parser.job import ScrapeJob
from wb_parser.urls import build_start_url

st.set_page_config(page_title="Wildberries Parser", page_icon="🛍️", layout="wide")

DEFAULTS = {
    "source": "Поиск по ключевому слову",
    "query": "",
    "category": None,
    "custom_url": "",
    "price_min": 0,
    "price_max": 0,
    "seller_rating": (0.0, 5.0),
    "rating_min": 0.0,
    "feedbacks_min": 0,
    "feedbacks_max": 0,
    "discount_min": 0,
    "limit": 100,
    "sort": "По популярности",
}
for key, value in DEFAULTS.items():
    st.session_state.setdefault(key, value)

STATUS_TEXT = {
    "idle": "Ожидание",
    "running": "Идёт сбор",
    "done": "Завершено",
    "stopped": "Остановлено",
    "error": "Ошибка",
}


@st.cache_data(ttl=24 * 3600, show_spinner="Загружаю категории Wildberries…")
def categories() -> list[dict]:
    return load_categories()


def reset_filters() -> None:
    for key, value in DEFAULTS.items():
        st.session_state[key] = value


def current_job() -> ScrapeJob | None:
    return st.session_state.get("job")


# ---------------------------------------------------------------- параметры
with st.sidebar:
    st.header("Параметры поиска")
    source = st.radio(
        "Источник",
        ["Поиск по ключевому слову", "Категория", "Ссылка на категорию WB"],
        key="source",
    )
    category_url = ""
    if source == "Поиск по ключевому слову":
        st.text_input("Название товара или ключевое слово", key="query",
                      placeholder="например, беспроводные наушники")
    elif source == "Категория":
        try:
            cats = categories()
            options = {c["path"]: c["url"] for c in cats}
            choice = st.selectbox("Категория", list(options), key="category",
                                  index=None, placeholder="Начните вводить название…")
            category_url = options.get(choice, "")
        except requests.RequestException as e:
            st.error(f"Список категорий недоступен: {e}. Используйте поиск или ссылку.")
    else:
        st.text_input("Ссылка на категорию или поиск WB", key="custom_url",
                      placeholder="https://www.wildberries.ru/catalog/...")

    st.subheader("Цена, ₽")
    c1, c2 = st.columns(2)
    c1.number_input("от", min_value=0, step=100, key="price_min")
    c2.number_input("до (0 — без огр.)", min_value=0, step=100, key="price_max")

    st.slider("Рейтинг продавца", 0.0, 5.0, step=0.1, format="%.1f", key="seller_rating")
    st.slider("Рейтинг товара, от", 0.0, 5.0, step=0.1, format="%.1f", key="rating_min")

    st.subheader("Количество отзывов")
    c1, c2 = st.columns(2)
    c1.number_input("от", min_value=0, step=10, key="feedbacks_min")
    c2.number_input("до (0 — без огр.)", min_value=0, step=10, key="feedbacks_max")

    st.slider("Скидка, от %", 0, 95, step=5, key="discount_min")
    st.select_slider("Сколько товаров найти", LIMIT_OPTIONS, key="limit")
    st.selectbox("Сортировка", list(SORTS), key="sort")

    job = current_job()
    running = bool(job and job.running)
    start = st.button("▶ Начать парсинг", type="primary", disabled=running, width="stretch")
    stop = st.button("■ Остановить парсинг", disabled=not running, width="stretch")
    st.button("↺ Очистить фильтры", on_click=reset_filters, disabled=running, width="stretch")

# ---------------------------------------------------------------- действия
if start:
    ss = st.session_state
    try:
        sort_param = SORTS[ss.sort][0]
        url = build_start_url(
            query=ss.query if source == "Поиск по ключевому слову" else "",
            category_url=category_url if source == "Категория" else "",
            custom_url=ss.custom_url if source == "Ссылка на категорию WB" else "",
            sort=sort_param,
            price_min=ss.price_min,
            price_max=ss.price_max,
        )
    except ValueError as e:
        st.sidebar.error(str(e))
    else:
        if ss.price_max and ss.price_min > ss.price_max:
            st.sidebar.error("Минимальная цена больше максимальной")
        elif ss.feedbacks_max and ss.feedbacks_min > ss.feedbacks_max:
            st.sidebar.error("Минимум отзывов больше максимума")
        else:
            filters = Filters(
                price_min=ss.price_min, price_max=ss.price_max,
                seller_rating_min=ss.seller_rating[0], seller_rating_max=ss.seller_rating[1],
                rating_min=ss.rating_min, feedbacks_min=ss.feedbacks_min,
                feedbacks_max=ss.feedbacks_max, discount_min=ss.discount_min,
            )
            new_job = ScrapeJob(url, filters, ss.limit)
            new_job.sort_label = ss.sort
            new_job.start()
            ss.job = new_job
            st.rerun()

if stop and job:
    job.stop()

# ---------------------------------------------------------------- шапка
st.title("🛍️ Wildberries Parser")
st.caption(
    "Сбор товаров с wildberries.ru по запросу или категории с фильтрами и экспортом в CSV/XLSX. "
    "Данные загружаются в отдельном окне браузера — не закрывайте его во время сбора."
)


@st.fragment(run_every=1.0 if running else None)
def progress_panel() -> None:
    job = current_job()
    if not job:
        st.info("Задайте параметры слева и нажмите «Начать парсинг».")
        return
    s = job.state
    found = min(len(job.matched), job.limit)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Статус", STATUS_TEXT.get(s.status, s.status))
    m2.metric("Найдено товаров", s.scanned, help="Уникальных товаров просмотрено в выдаче")
    m3.metric("Прошли фильтры", f"{found} / {job.limit}")
    m4.metric("Время", time.strftime("%M:%S", time.gmtime(s.elapsed)))
    st.progress(found / job.limit if job.limit else 0.0, text=s.message or "…")
    if s.status == "error":
        st.error(s.message)
    with st.expander(f"Журнал · страниц: {s.pages}, дубликатов: {s.duplicates}, ошибок сервера: {s.errors}"):
        st.code("\n".join(s.log[-30:]) or "—", language=None)
    # Сбор закончился — перерисовать страницу целиком, чтобы показать результаты.
    if not job.running and st.session_state.get("shown_job") is not job:
        st.session_state.shown_job = job
        st.rerun(scope="app")


progress_panel()

# ---------------------------------------------------------------- результаты
job = current_job()
if job and not job.running:
    items = job.results()
    if not items:
        if job.state.status != "error":
            st.warning("Подходящих товаров не найдено. Ослабьте фильтры или измените запрос.")
    else:
        df = to_frame(items)
        _, col, asc = SORTS[getattr(job, "sort_label", "По популярности")]
        if col:
            df = df.sort_values(col, ascending=asc, na_position="last", kind="stable")
        view = df.copy()
        for c in ("Название", "Бренд", "Категория", "Продавец"):
            view[c] = view[c].fillna(NO_DATA)

        st.subheader(f"Результаты · {len(df)}")
        no_seller = int(df["Рейтинг продавца"].isna().sum())
        if no_seller:
            st.caption(f"Рейтинг продавца отсутствует в данных WB у {no_seller} товаров.")
        st.dataframe(
            view,
            hide_index=True,
            width="stretch",
            height=560,
            column_order=["Изображение", *[c for c in view.columns if c != "Изображение"]],
            column_config={
                "Изображение": st.column_config.ImageColumn("Фото", width="small"),
                "Ссылка": st.column_config.LinkColumn("Ссылка", display_text="Открыть"),
                "Артикул": st.column_config.NumberColumn(format="%d"),
                "Цена, ₽": st.column_config.NumberColumn(format="%.0f ₽"),
                "Старая цена, ₽": st.column_config.NumberColumn(format="%.0f ₽"),
                "Скидка, %": st.column_config.NumberColumn(format="%d%%"),
                "Рейтинг товара": st.column_config.NumberColumn(format="%.1f ⭐"),
                "Рейтинг продавца": st.column_config.NumberColumn(format="%.1f"),
                "Название": st.column_config.TextColumn(width="large"),
            },
        )
        st.caption("Пустая числовая ячейка — «Нет данных»: WB не передал это значение. "
                   "Столбцы можно сортировать кликом по заголовку.")

        stamp = time.strftime("%Y%m%d_%H%M")
        e1, e2, _ = st.columns([1, 1, 3])
        e1.download_button("⬇ Экспорт CSV", to_csv(df), f"wb_products_{stamp}.csv",
                           "text/csv", width="stretch")
        e2.download_button("⬇ Экспорт XLSX", to_xlsx(df), f"wb_products_{stamp}.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           width="stretch")
