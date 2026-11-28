"""Дерево категорий из открытого статического JSON Wildberries."""

import requests

from .config import MENU_URL


def load_categories(timeout: float = 15) -> list[dict]:
    """Вернуть плоский список категорий: {"path": "Электроника / ...", "url": "/catalog/..."}.

    Бросает requests.RequestException, если источник недоступен.
    """
    resp = requests.get(MENU_URL, timeout=timeout)
    resp.raise_for_status()
    result: list[dict] = []

    def walk(nodes: list[dict], prefix: str) -> None:
        for node in nodes:
            name = node.get("name", "").strip()
            url = node.get("url", "")
            path = f"{prefix} / {name}" if prefix else name
            # Пропускаем промо-разделы без каталога (например, /promos).
            if url.startswith("/catalog/"):
                result.append({"path": path, "url": url})
            walk(node.get("childs") or [], path)

    walk(resp.json(), "")
    return result
