"""Проверка парсера на реальных данных Wildberries (открывает окно браузера).

Запуск из корня проекта: python tests/check_live.py
"""

import sys
import time
from io import BytesIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402
import requests  # noqa: E402

from wb_parser import categories as cat_mod  # noqa: E402
from wb_parser.export import to_csv, to_frame, to_xlsx  # noqa: E402
from wb_parser.filters import Filters  # noqa: E402
from wb_parser.job import ScrapeJob  # noqa: E402
from wb_parser.urls import build_start_url  # noqa: E402

RESULTS = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append(ok)
    print(f"[{'OK' if ok else 'FAIL'}] {name} {detail}")


def run(url: str, filters: Filters, limit: int, stop_after: float | None = None) -> ScrapeJob:
    job = ScrapeJob(url, filters, limit)
    job.start()
    t0 = time.time()
    while job.running:
        if stop_after and time.time() - t0 > stop_after:
            job.stop()
            stop_after = None
        time.sleep(1)
    s = job.state
    print(f"   -> {s.status}: {s.message} | просмотрено {s.scanned}, страниц {s.pages}, "
          f"дубликатов {s.duplicates}, {s.elapsed:.0f} c")
    return job


# 1. Категория (из открытого меню WB)
cats = cat_mod.load_categories()
headphones = next(c for c in cats if c["path"].endswith("Наушники и гарнитуры"))
print("Категория:", headphones["path"])
f1 = Filters(price_min=1000, price_max=10000, seller_rating_min=4.5, seller_rating_max=5.0,
             rating_min=4.5, feedbacks_min=100)
job = run(build_start_url(category_url=headphones["url"], price_min=1000, price_max=10000), f1, 300)
items = job.results()
check("1. Поиск по категории", job.state.status == "done" and len(items) > 0, f"({len(items)} шт.)")
check("3. Цена 1000–10000", all(1000 <= p["price"] <= 10000 for p in items))
check("4. Рейтинг продавца 4.5–5.0",
      all(p["supplier_rating"] is not None and 4.5 <= p["supplier_rating"] <= 5 for p in items))
check("5. Рейтинг товара ≥ 4.5", all(p["rating"] >= 4.5 for p in items))
check("6. Отзывы ≥ 100", all(p["feedbacks"] >= 100 for p in items))
check("7. Ограничение количества (≤300)", len(items) <= 300, f"({len(items)})")
ids = [p["id"] for p in items]
check("8. Дубликатов в результате нет", len(ids) == len(set(ids)),
      f"(отброшено дубликатов: {job.state.duplicates})")
check("   Фото есть у всех", all(p["image"] for p in items),
      f"(без фото: {sum(not p['image'] for p in items)})")
check("   Категория заполнена", all(p.get("category") for p in items))

# 2. Ключевое слово + сортировка по цене + скидка + максимум отзывов
f2 = Filters(discount_min=30, feedbacks_max=5000, rating_min=4.0)
job2 = run(build_start_url(query="термокружка", sort="priceup"), f2, 50)
items2 = job2.results()
check("2. Поиск по ключевому слову", job2.state.status == "done" and len(items2) > 0,
      f"({len(items2)} шт.)")
check("   Ограничение 50", len(items2) <= 50)
check("   Скидка ≥ 30% и отзывов ≤ 5000",
      all(p["discount"] >= 30 and p["feedbacks"] <= 5000 for p in items2))
prices = [p["price"] for p in items2]
check("   Сортировка сайта priceup", prices == sorted(prices), f"(цены {prices[:5]}…)")

# 9–10. Экспорт
df = to_frame(items)
csv_df = pd.read_csv(BytesIO(to_csv(df)), sep=";", encoding="utf-8-sig")
check("9. Экспорт CSV", len(csv_df) == len(df) and list(csv_df.columns) == list(df.columns))
xlsx_df = pd.read_excel(BytesIO(to_xlsx(df)))
check("10. Экспорт XLSX", len(xlsx_df) == len(df) and list(xlsx_df.columns) == list(df.columns))
Path("examples").mkdir(exist_ok=True)
Path("examples/headphones_example.xlsx").write_bytes(to_xlsx(df))
Path("examples/headphones_example.csv").write_bytes(to_csv(df))

# 11. Ошибки и недоступность источника
job3 = run("https://www.wildberries.invalid/catalog/0/search.aspx?search=x", Filters(), 50)
check("11a. Недоступный сайт -> понятная ошибка", job3.state.status == "error", f"«{job3.state.message}»")
try:
    build_start_url(custom_url="https://example.com/catalog")
    check("11b. Чужая ссылка отклоняется", False)
except ValueError as e:
    check("11b. Чужая ссылка отклоняется", True, f"«{e}»")
cat_mod.MENU_URL = "https://static-basket-01.wbbasket.ru/vol0/data/no-such-file.json"
try:
    cat_mod.load_categories(timeout=10)
    check("11c. Ошибка загрузки категорий", False)
except requests.RequestException as e:
    check("11c. Ошибка загрузки категорий", True, f"({type(e).__name__})")

# Остановка сбора
job4 = run(build_start_url(query="чехол"), Filters(rating_min=4.9, feedbacks_min=100000), 1000,
           stop_after=8)
check("   Остановка сбора", job4.state.status == "stopped")

print(f"\nИтого: {sum(RESULTS)}/{len(RESULTS)} проверок пройдено")
