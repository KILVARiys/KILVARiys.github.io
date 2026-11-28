"""Таблица результатов и экспорт в CSV / XLSX."""

from io import BytesIO

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .config import NO_DATA

# Ключ товара -> заголовок столбца (порядок = порядок в таблице).
COLUMNS = {
    "id": "Артикул",
    "name": "Название",
    "brand": "Бренд",
    "category": "Категория",
    "price": "Цена, ₽",
    "old_price": "Старая цена, ₽",
    "discount": "Скидка, %",
    "rating": "Рейтинг товара",
    "feedbacks": "Отзывы",
    "supplier": "Продавец",
    "supplier_rating": "Рейтинг продавца",
    "stock": "Остаток, шт. (до 50)",
    "pics": "Фото, шт.",
    "url": "Ссылка",
    "image": "Изображение",
}

WIDTHS = {
    "Артикул": 13, "Название": 50, "Бренд": 18, "Категория": 24, "Цена, ₽": 11,
    "Старая цена, ₽": 14, "Скидка, %": 10, "Рейтинг товара": 10, "Отзывы": 10,
    "Продавец": 28, "Рейтинг продавца": 11, "Остаток, шт. (до 50)": 11, "Фото, шт.": 9,
    "Ссылка": 48, "Изображение": 48,
}


def to_frame(products: list[dict]) -> pd.DataFrame:
    """Типизированная таблица: числа остаются числами, пропуски — пустыми."""
    df = pd.DataFrame(products, columns=list(COLUMNS)).rename(columns=COLUMNS)
    for col in ("Цена, ₽", "Старая цена, ₽", "Рейтинг товара", "Рейтинг продавца"):
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("Float64")
    for col in ("Скидка, %", "Отзывы", "Остаток, шт. (до 50)", "Фото, шт.", "Артикул"):
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")
    return df


def _with_no_data(df: pd.DataFrame) -> pd.DataFrame:
    return df.astype(object).where(df.notna(), NO_DATA)


def to_csv(df: pd.DataFrame) -> bytes:
    # utf-8-sig и «;» — чтобы файл корректно открывался в русском Excel.
    return _with_no_data(df).to_csv(index=False, sep=";").encode("utf-8-sig")


def to_xlsx(df: pd.DataFrame) -> bytes:
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        _with_no_data(df).to_excel(writer, index=False, sheet_name="Товары")
        ws = writer.sheets["Товары"]
        header_fill = PatternFill("solid", fgColor="7B2CBF")
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.row_dimensions[1].height = 32
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

        formats = {"Цена, ₽": "#,##0.00", "Старая цена, ₽": "#,##0.00",
                   "Рейтинг товара": "0.0", "Рейтинг продавца": "0.0",
                   "Отзывы": "#,##0", "Остаток, шт. (до 50)": "#,##0", "Артикул": "0"}
        for idx, name in enumerate(df.columns, start=1):
            letter = get_column_letter(idx)
            ws.column_dimensions[letter].width = WIDTHS.get(name, 14)
            for cell in ws[letter][1:]:
                if name in formats and isinstance(cell.value, (int, float)):
                    cell.number_format = formats[name]
                if name in ("Ссылка", "Изображение") and str(cell.value).startswith("http"):
                    cell.hyperlink = cell.value
                    cell.font = Font(color="0563C1", underline="single")
                if name == "Название":
                    cell.alignment = Alignment(wrap_text=True, vertical="top")
    return buf.getvalue()
