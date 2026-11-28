"""Названия категорий (предметов) товаров.

В ответе выдачи у товара есть только subjectId. Названия берём:
1) из блока фильтров выдачи (xsubject) — там самые частые предметы;
2) для остальных — из открытой статической карточки товара card.json
   на CDN WB (поле subj_name), один запрос на предмет.
"""

import re
import time

import requests

from .config import STATIC_PAUSE


def card_json_url(image_url: str | None) -> str | None:
    """Карточка лежит на том же CDN, что и фото: .../{id}/info/ru/card.json."""
    if not image_url:
        return None
    url, n = re.subn(r"/images/.*$", "/info/ru/card.json", image_url)
    return url if n else None


def fetch_subject_name(image_url: str | None, session: requests.Session) -> str | None:
    url = card_json_url(image_url)
    if not url:
        return None
    for attempt in range(3):
        try:
            resp = session.get(url, timeout=10)
            if resp.status_code == 429:
                time.sleep(2 * (attempt + 1))
                continue
            if resp.status_code != 200:
                return None
            return resp.json().get("subj_name")
        except (requests.RequestException, ValueError):
            time.sleep(1)
        finally:
            time.sleep(STATIC_PAUSE)
    return None
