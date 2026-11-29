"""Экспорт объявлений в Excel (.xlsx) и CSV (UTF-8 с BOM, разделитель «;»)."""
from __future__ import annotations

import io
from typing import Any, Iterable

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from config import NO_DATA

# ключ нормализованного объявления → заголовок столбца
EXPORT_COLUMNS: list[tuple[str, str]] = [
    ("id", "ID объявления"),
    ("title", "Название"),
    ("mark", "Марка"),
    ("model", "Модель"),
    ("year", "Год выпуска"),
    ("price", "Цена, ₽"),
    ("mileage", "Пробег, км"),
    ("body_type", "Тип кузова"),
    ("engine", "Двигатель"),
    ("transmission", "Коробка передач"),
    ("drive", "Привод"),
    ("owners", "Количество владельцев"),
    ("region", "Регион"),
    ("city", "Город"),
    ("seller_name", "Продавец"),
    ("seller_type", "Тип продавца"),
    ("seller_rating", "Рейтинг продавца"),
    ("seller_reviews", "Количество отзывов"),
    ("published_at", "Дата публикации"),
    ("detected_at", "Дата обнаружения"),
    ("url", "Ссылка на объявление"),
]
RATING_KEYS = {"seller_rating", "seller_reviews"}


def engine_label(o: dict[str, Any]) -> str | None:
    parts = [o.get("engine_type")]
    if o.get("engine_volume"):
        parts.append(f"{o['engine_volume']} л")
    if o.get("power"):
        parts.append(f"{o['power']} л.с.")
    text = ", ".join(str(p) for p in parts if p)
    return text or None


def to_rows(offers: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for o in offers:
        row = {}
        for key, header in EXPORT_COLUMNS:
            value = engine_label(o) if key == "engine" else o.get(key)
            if value is None and key in RATING_KEYS:
                value = NO_DATA      # не придумываем рейтинг
            row[header] = value
        rows.append(row)
    return rows


def to_dataframe(offers: Iterable[dict[str, Any]]) -> pd.DataFrame:
    return pd.DataFrame(to_rows(offers), columns=[h for _, h in EXPORT_COLUMNS])


def to_csv_bytes(offers: Iterable[dict[str, Any]]) -> bytes:
    """UTF-8 с BOM — Excel корректно показывает кириллицу; пустые значения — пустые ячейки."""
    df = to_dataframe(offers)
    # Русский Excel ждёт десятичную запятую, иначе «4.8» превращается в дату
    df["Рейтинг продавца"] = df["Рейтинг продавца"].map(lambda v: str(v).replace(".", ",") if isinstance(v, float) else v)
    csv_text = df.to_csv(index=False, sep=";", na_rep="", lineterminator="\r\n")
    return ("﻿" + csv_text).encode("utf-8")


def to_excel_bytes(offers: Iterable[dict[str, Any]], sheet_title: str = "Объявления") -> bytes:
    rows = to_rows(offers)
    headers = [h for _, h in EXPORT_COLUMNS]
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_title[:31]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F2937")
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    url_col = headers.index("Ссылка на объявление") + 1
    price_col = headers.index("Цена, ₽") + 1
    mileage_col = headers.index("Пробег, км") + 1
    for r in rows:
        ws.append([r[h] for h in headers])
        row_idx = ws.max_row
        link = ws.cell(row=row_idx, column=url_col)
        if link.value:
            link.hyperlink = link.value
            link.font = Font(color="0563C1", underline="single")
        for col in (price_col, mileage_col):
            ws.cell(row=row_idx, column=col).number_format = "# ##0"
    for idx, header in enumerate(headers, start=1):
        width = max([len(str(header))] + [len(str(r[header])) for r in rows[:200] if r[header] is not None])
        ws.column_dimensions[get_column_letter(idx)].width = min(max(10, width + 2), 60)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
