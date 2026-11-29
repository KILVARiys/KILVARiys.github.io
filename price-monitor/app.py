"""Монитор цен конкурентов — интерфейс на Streamlit.

Запуск: streamlit run app.py
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from pricemon import matcher as M
from pricemon import notify, pricelist, report
from pricemon.db import DB
from pricemon.http import PoliteClient
from pricemon.monitor import Progress, run_check
from pricemon.scheduler import JOB_ID, background
from pricemon.shops import SHOPS
from pricemon.sitemap import build_index

load_dotenv()
st.set_page_config(page_title="Монитор цен конкурентов", page_icon="📊", layout="wide")
DEMO = Path(__file__).parent / "examples" / "demo_pricelist.xlsx"
INTERVALS = {"каждый час": 1, "каждые 3 часа": 3, "каждые 6 часов": 6, "раз в 12 часов": 12, "раз в сутки": 24}
POS_COLORS = {report.POS_EXPENSIVE: "#f8d7da", report.POS_CHEAPEST: "#d4edda", report.POS_MARKET: "#fff3cd"}


@st.cache_resource
def get_db() -> DB:
    return DB()


@dataclass
class Job:
    thread: threading.Thread | None = None
    progress: Progress = field(default_factory=Progress)
    stop: threading.Event = field(default_factory=threading.Event)
    error: str = ""
    kind: str = ""

    @property
    def running(self) -> bool:
        return self.thread is not None and self.thread.is_alive()


@st.cache_resource
def get_job() -> Job:
    return Job()


@st.cache_resource
def get_scheduler() -> dict:
    return {"sch": None, "hours": None}


@st.cache_data(ttl=3600, show_spinner="Проверяю robots.txt магазинов…")
def shop_methods(_sitemap_counts: tuple) -> dict[str, str]:
    client = PoliteClient()
    counts = dict(_sitemap_counts)
    out = {}
    for key, shop in SHOPS.items():
        if client.allowed(shop.search_link("test")):
            out[key] = "поиск по сайту разрешён"
        elif shop.sitemap_url and counts.get(key):
            out[key] = f"поиск закрыт, сопоставление по карте сайта ({counts[key]:,} товаров)".replace(",", " ")
        elif shop.sitemap_url:
            out[key] = "поиск закрыт — загрузите карту сайта"
        else:
            out[key] = "поиск закрыт в robots.txt — только по ссылкам из прайса"
    return out


db = get_db()
job = get_job()


def start(kind: str, target) -> None:
    job.progress, job.stop, job.error, job.kind = Progress(), threading.Event(), "", kind

    def runner():
        try:
            target()
        except Exception as e:  # noqa: BLE001
            job.error = str(e)

    job.thread = threading.Thread(target=runner, daemon=True)
    job.thread.start()


def fmt_money(v) -> str:
    return "" if v is None or (isinstance(v, float) and pd.isna(v)) else f"{v:,.0f} ₽".replace(",", " ")


# ================================================================= боковая панель
with st.sidebar:
    st.header("Магазины-конкуренты")
    counts = tuple((k, db.sitemap_count(k)) for k in SHOPS)
    methods = shop_methods(counts)
    saved = db.get_setting("shops", "chitai-gorod,bookvoed,book24,my-shop").split(",")
    chosen = []
    for key, shop in SHOPS.items():
        if st.checkbox(shop.name, value=key in saved, key=f"shop_{key}", help=shop.base):
            chosen.append(key)
        st.caption(methods[key])
    if ",".join(chosen) != ",".join(saved):
        db.set_setting("shops", ",".join(chosen))

    st.divider()
    items_count = len(db.items())
    if job.running:
        if st.button("⏹ Остановить", use_container_width=True):
            job.stop.set()
    else:
        if st.button("▶ Проверить цены сейчас", type="primary", use_container_width=True,
                     disabled=not items_count or not chosen):
            def check():
                run_check(db, chosen, progress=job.progress, stop=job.stop)
                notify.send(notify.alerts(db, float(db.get_setting("drop_pct", "5"))))
            start("check", check)
            st.rerun()
        if not items_count:
            st.caption("Сначала загрузите прайс на вкладке «Прайс».")

    st.subheader("Расписание")
    holder = get_scheduler()
    auto = st.toggle("Проверять автоматически", value=db.get_setting("auto", "0") == "1")
    label = st.selectbox("Как часто", list(INTERVALS),
                         index=list(INTERVALS.values()).index(int(db.get_setting("interval_hours", "6"))))
    hours = INTERVALS[label]
    db.set_setting("auto", "1" if auto else "0")
    db.set_setting("interval_hours", str(hours))
    if auto and (holder["sch"] is None or holder["hours"] != hours):
        if holder["sch"] is not None:
            holder["sch"].shutdown(wait=False)
        holder["sch"], holder["hours"] = background(db, hours), hours
    elif not auto and holder["sch"] is not None:
        holder["sch"].shutdown(wait=False)
        holder["sch"], holder["hours"] = None, None
    if holder["sch"] is not None:
        nxt = holder["sch"].get_job(JOB_ID).next_run_time
        st.caption(f"Следующая проверка: {nxt:%d.%m %H:%M}")
    st.caption("Без открытого интерфейса: `python -m pricemon.scheduler`")

    st.subheader("Уведомления в Telegram")
    drop = st.number_input("Сообщать, если конкурент снизил цену на, %", 1, 90,
                           int(float(db.get_setting("drop_pct", "5"))))
    db.set_setting("drop_pct", str(drop))
    st.caption("Также — если конкурент стал дешевле вас.")
    st.caption("✅ Бот подключён" if notify.configured() else "Не настроено: TG_BOT_TOKEN и TG_CHAT_ID в .env")

    st.subheader("Карта сайта")
    for key, shop in SHOPS.items():
        if shop.sitemap_url:
            n = db.sitemap_count(key)
            if st.button(f"Обновить индекс: {shop.name}", disabled=job.running, use_container_width=True,
                         help="Скачивает sitemap.xml магазина (~1 мин). Нужен, если поиск по сайту закрыт."):
                start("sitemap", lambda s=shop: build_index(db, PoliteClient(timeout=120), s,
                                                            progress=lambda m: job.progress.current.update(карта=m)))
                st.rerun()
            st.caption(f"{shop.name}: {n:,} товаров в индексе".replace(",", " "))


# ================================================================= прогресс
@st.fragment(run_every=1.0)
def progress_panel():
    if job.running:
        p = job.progress
        if job.kind == "check":
            frac = p.done / p.total if p.total else 0
            st.progress(frac, text=f"Проверка: {p.done} из {p.total}")
            for shop, title in list(p.current.items()):
                st.caption(f"{shop}: {title}")
        else:
            st.info(" · ".join(p.current.values()) or "Загружаю карту сайта…")
        st.session_state["was_running"] = True
    elif st.session_state.pop("was_running", False):
        st.rerun()


st.title("Монитор цен конкурентов")
st.caption("Сравнивает ваш прайс с ценами книжных магазинов: сопоставление по ISBN, история цен, "
           "отчёт Excel и уведомления. Данные только с открытых страниц, в рамках robots.txt.")
progress_panel()
if job.error:
    st.error(f"Ошибка: {job.error}")
for msg in job.progress.errors:
    st.warning(msg)

tab_sum, tab_ch, tab_hist, tab_match, tab_price, tab_log = st.tabs(
    ["Сводка", "Изменения", "История цен", "Сопоставление", "Прайс", "Журнал"])

shop_names = [SHOPS[k].name for k in chosen]

# ----------------------------------------------------------------- сводка
with tab_sum:
    summ, _ = report.summary(db, chosen)
    if summ.empty:
        st.info("Загрузите прайс на вкладке «Прайс» и запустите проверку.")
    else:
        last = db.one("SELECT finished_at FROM runs WHERE status IN ('done','stopped') ORDER BY id DESC LIMIT 1")
        if last and last["finished_at"]:
            st.caption(f"Последняя проверка: {datetime.fromisoformat(last['finished_at']):%d.%m.%Y %H:%M}")
        pos = summ["Позиция"].value_counts()
        c = st.columns(4)
        c[0].metric("Позиций в прайсе", len(summ))
        c[1].metric("Дороже минимума", int(pos.get(report.POS_EXPENSIVE, 0)))
        c[2].metric("На уровне рынка", int(pos.get(report.POS_MARKET, 0)))
        c[3].metric("Дешевле всех", int(pos.get(report.POS_CHEAPEST, 0)))

        f1, f2 = st.columns([2, 3])
        only = f1.selectbox("Показать", ["Все позиции", report.POS_EXPENSIVE, report.POS_MARKET,
                                         report.POS_CHEAPEST, report.POS_NO_COMP])
        text = f2.text_input("Поиск по названию или автору", placeholder="например, Булгаков")
        view = summ if only == "Все позиции" else summ[summ["Позиция"] == only]
        if text:
            mask = view["Название"].str.contains(text, case=False) | view["Автор"].str.contains(text, case=False)
            view = view[mask]

        # в ячейках магазинов бывают и числа, и пометки («нет в наличии») — показываем всё текстом
        show = view.copy()
        for col in ["Моя цена", *shop_names, "Мин. у конкурентов"]:
            if col in show:
                show[col] = show[col].map(lambda v: fmt_money(v) if isinstance(v, (int, float)) else (v or "—"))
        show["Разница, ₽"] = show["Разница, ₽"].map(lambda v: "" if pd.isna(v) else f"{v:+,.0f} ₽".replace(",", " "))
        show["Разница, %"] = show["Разница, %"].map(lambda v: "" if pd.isna(v) else f"{v:+.1f}%")
        styled = show.style.apply(lambda r: [f"background-color: {POS_COLORS[r['Позиция']]}; color: #1b1f24"
                                             if r["Позиция"] in POS_COLORS else ""] * len(r), axis=1)
        st.dataframe(styled, hide_index=True, use_container_width=True, height=min(36 * len(show) + 40, 700),
                     column_config={"Название": st.column_config.TextColumn(width="large")})
        st.caption("«проверить» — найден похожий товар, но ISBN не совпал: подтвердите его на вкладке "
                   "«Сопоставление». «нужна ссылка» — поиск на сайте закрыт, укажите ссылку в прайсе. "
                   "Красный — вы дороже минимума, жёлтый — на уровне рынка (до +2 %), зелёный — дешевле всех.")
        d1, d2, _ = st.columns([1, 1, 3])
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
        d1.download_button("⬇ Отчёт Excel", report.to_xlsx(db, chosen), f"prices_{stamp}.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           use_container_width=True, type="primary")
        d2.download_button("⬇ CSV", report.to_csv(db, chosen), f"prices_{stamp}.csv", "text/csv",
                           use_container_width=True)

# --------------------------------------------------------------- изменения
with tab_ch:
    ch = report.changes(db)
    if ch.empty:
        st.info("Изменений пока нет. Они появятся после второй проверки, если цена или наличие поменяются.")
    else:
        st.dataframe(ch, hide_index=True, use_container_width=True,
                     column_config={"Ссылка": st.column_config.LinkColumn(display_text="открыть"),
                                    "Было": st.column_config.NumberColumn(format="%.0f ₽"),
                                    "Стало": st.column_config.NumberColumn(format="%.0f ₽"),
                                    "Изменение, ₽": st.column_config.NumberColumn(format="%+.0f ₽"),
                                    "Изменение, %": st.column_config.NumberColumn(format="%+.1f%%"),
                                    "Моя цена": st.column_config.NumberColumn(format="%.0f ₽")})

# ------------------------------------------------------------------ история
with tab_hist:
    hist = report.history(db)
    if hist.empty:
        st.info("История появится после первой проверки.")
    else:
        title = st.selectbox("Книга", sorted(hist["Название"].unique()))
        h = hist[hist["Название"] == title].copy()
        h["Дата"] = pd.to_datetime(h["Дата"])
        mine = next((i["my_price"] for i in db.items() if i["title"] == title), None)
        chart = alt.Chart(h).mark_line(point=True).encode(
            x=alt.X("Дата:T", title=None), y=alt.Y("Цена:Q", title="Цена, ₽", scale=alt.Scale(zero=False)),
            color=alt.Color("Магазин:N"), tooltip=["Магазин", "Дата", "Цена", "Старая цена", "Наличие"])
        if mine:
            chart += alt.Chart(pd.DataFrame({"y": [mine]})).mark_rule(strokeDash=[6, 4], color="#d33").encode(y="y:Q")
            st.caption(f"Пунктир — ваша цена: {fmt_money(mine)}")
        st.altair_chart(chart, use_container_width=True)
        if h["Дата"].nunique() < 2:
            st.caption("Пока одна проверка — линия появится после следующих.")
        st.dataframe(h.sort_values("Дата", ascending=False), hide_index=True, use_container_width=True)

# ------------------------------------------------------------ сопоставление
with tab_match:
    mt = report.matching(db)
    if mt.empty:
        st.info("Сопоставление появится после первой проверки.")
    else:
        counts = mt["Статус"].value_counts()
        st.caption(" · ".join(f"{k}: {v}" for k, v in counts.items()))
        status_filter = st.multiselect("Статус", list(M.STATUS_TEXT.values()), placeholder="все статусы")
        view = mt[mt["Статус"].isin(status_filter)] if status_filter else mt
        st.dataframe(view.drop(columns=["id"]), hide_index=True, use_container_width=True,
                     column_config={"Ссылка": st.column_config.LinkColumn(display_text="открыть")})

        fuzzy = mt[mt["Статус"] == M.STATUS_TEXT[M.FUZZY]]
        if not fuzzy.empty:
            st.subheader("Проверить похожие товары")
            st.caption("ISBN не совпал — это может быть другое издание. Подтвердите, если цену можно сравнивать.")
            opts = {f"{r['Название']} → {r['Магазин']}: {r['Найдено на сайте']}": r["id"]
                    for r in fuzzy.to_dict("records")}
            pick = st.selectbox("Пара", list(opts))
            b1, b2, _ = st.columns([1, 1, 3])
            if b1.button("✓ Подтвердить", use_container_width=True):
                db.set_match_status(opts[pick], M.CONFIRMED)
                st.rerun()
            if b2.button("✕ Отклонить", use_container_width=True):
                db.set_match_status(opts[pick], M.REJECTED)
                st.rerun()

        st.subheader("Указать ссылку вручную")
        st.caption("Для магазинов, где поиск закрыт, или если найдено не то издание. "
                   "ISBN по ссылке проверится при следующей проверке.")
        items = {f"{i['title']} ({i['isbn'] or 'без ISBN'})": i["id"] for i in db.items()}
        l1, l2 = st.columns([3, 1])
        it_label = l1.selectbox("Позиция", list(items), key="link_item")
        shop_key = l2.selectbox("Магазин", list(SHOPS), format_func=lambda k: SHOPS[k].name, key="link_shop")
        url = st.text_input("Ссылка на товар", placeholder=SHOPS[shop_key].base + "/…")
        if st.button("Сохранить ссылку", disabled=not url):
            if not url.startswith(SHOPS[shop_key].base.replace("www.", "")) and not url.startswith(SHOPS[shop_key].base):
                st.error(f"Ссылка должна вести на {SHOPS[shop_key].base}")
            else:
                db.save_match(items[it_label], shop_key, url=url.strip(), status=M.PENDING_LINK, method="manual",
                              score=0, found_title="", found_isbns="")
                st.success("Сохранено. Цена появится после следующей проверки.")

# -------------------------------------------------------------------- прайс
with tab_price:
    st.markdown("Excel или CSV с колонками **ISBN**, **Название**, **Автор**, **Моя цена**. "
                "Необязательно: колонки «Ссылка Book24», «Ссылка Майшоп» — для магазинов, где поиск закрыт.")
    up = st.file_uploader("Прайс", type=["xlsx", "xls", "csv"])
    use_demo = st.button("Взять демо-прайс (18 книг)")
    data, name = (up.getvalue(), up.name) if up else (None, None)
    if use_demo:
        st.session_state["demo"] = True
    if data is None and st.session_state.get("demo"):
        data, name = DEMO.read_bytes(), DEMO.name
        st.caption("Демо-прайс вымышленного магазина: ISBN и книги настоящие, «Моя цена» придумана для примера.")
    if data is not None:
        try:
            df = pricelist.read_table(data, name)
            new_items, links, warnings = pricelist.parse(df)
        except ValueError as e:
            st.error(str(e))
        else:
            cols = pricelist.detect_columns(list(df.columns))
            st.caption("Колонки: " + ", ".join(f"{k} ← «{v}»" for k, v in cols.items()))
            for w in warnings:
                st.warning(w)
            st.dataframe(df, hide_index=True, use_container_width=True, height=300)
            replace = st.button(f"Загрузить в мониторинг ({len(new_items)} позиций)", type="primary",
                                disabled=job.running)
            if items_count:
                st.caption("Текущий прайс, сопоставления и история цен будут заменены.")
            if replace:
                db.replace_items(new_items, links)
                st.session_state.pop("demo", None)
                st.success("Прайс загружен. Запустите проверку в боковой панели.")
                st.rerun()
    elif items_count:
        cur = pd.DataFrame([dict(r) for r in db.items()])[["isbn", "title", "author", "my_price"]]
        cur.columns = ["ISBN", "Название", "Автор", "Моя цена"]
        st.caption(f"Сейчас в мониторинге {items_count} позиций")
        st.dataframe(cur, hide_index=True, use_container_width=True)

# ------------------------------------------------------------------- журнал
with tab_log:
    runs = db.runs()
    if not runs:
        st.info("Проверок ещё не было.")
    else:
        status_ru = {"done": "готово", "stopped": "остановлено", "error": "ошибка", "running": "идёт"}
        st.dataframe(pd.DataFrame([{"№": r["id"], "Начало": r["started_at"].replace("T", " "),
                                    "Конец": (r["finished_at"] or "").replace("T", " "),
                                    "Статус": status_ru.get(r["status"], r["status"]), "Запросов": r["requests"],
                                    "Примечание": r["note"]} for r in runs]),
                     hide_index=True, use_container_width=True)
        rid = st.selectbox("Журнал проверки", [r["id"] for r in runs])
        for r in db.run_log(rid):
            icon = {"error": "🔴", "warning": "🟡"}.get(r["level"], "⚪")
            st.text(f"{icon} {r['at'][11:]}  {r['message']}")
