"""Сбор выдачи через видимое окно браузера.

Сайт WB отдаёт данные только настоящему браузеру (JS-проверка от ботов).
Поэтому парсер открывает обычное окно Chromium, загружает страницу поиска
или категории и прокручивает её колесом мыши — как обычный посетитель.
Товары берутся из ответов, которые страница сама получает от сервера WB.
Проверку парсер не решает и не обходит: если сайт показывает её,
пользователь проходит её сам в открытом окне.
"""

import random
import threading
import time
from typing import Callable, Iterator

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from .config import (
    BROWSER_CHANNELS,
    CATALOG_MARK,
    FILTERS_MARK,
    FIRST_PAGE_TIMEOUT,
    IDLE_ROUNDS_LIMIT,
    MANUAL_CHECK_TIMEOUT,
    PROFILE_DIR,
    SCROLL_PAUSE,
    SEARCH_API_MARK,
)


class ScrapeError(Exception):
    """Ошибка сбора с понятным пользователю текстом."""


# Ссылки на изображения берём из карточек, которые сайт уже отрисовал.
_JS_IMAGES = """() => {
  const m = {};
  document.querySelectorAll('article[data-nm-id]').forEach(a => {
    const img = a.querySelector('img');
    const src = img && (img.currentSrc || img.src);
    if (src && !src.startsWith('data:')) m[a.dataset.nmId] = src;
  });
  return m;
}"""


def _friendly(err: Exception) -> str:
    text = str(err)
    if "Executable doesn't exist" in text or "spawn" in text:
        return (
            "Не удалось запустить браузер. Установите Google Chrome или Microsoft Edge, "
            "либо выполните: python -m playwright install chromium"
        )
    if "ERR_INTERNET_DISCONNECTED" in text or "ERR_NAME_NOT_RESOLVED" in text:
        return "Нет подключения к интернету или сайт wildberries.ru недоступен."
    if "ERR_" in text or "Timeout" in text:
        return f"Не удалось загрузить страницу Wildberries: {text.splitlines()[0]}"
    if "closed" in text.lower():
        return "Окно браузера было закрыто во время сбора."
    return f"Ошибка браузера: {text.splitlines()[0]}"


def iter_listing(
    start_url: str, stop: threading.Event, log: Callable[[str], None]
) -> Iterator[dict]:
    """Открыть выдачу и отдавать порции данных после каждой прокрутки.

    Порция: {"products": [...сырые товары...], "subjects": {id: name},
             "images": {nm_id: url}, "pages": int, "errors": [статусы]}.
    Генератор завершается, когда выдача закончилась.
    """
    try:
        with sync_playwright() as pw:
            ctx = _launch(pw, log)
            try:
                yield from _scroll_loop(ctx, start_url, stop, log)
            finally:
                try:
                    ctx.close()
                except PlaywrightError:
                    pass
    except PlaywrightError as e:
        raise ScrapeError(_friendly(e)) from e


def _launch(pw, log):
    """Открыть окно установленного Chrome, затем Edge, затем Chromium из Playwright."""
    last_err = None
    for channel in BROWSER_CHANNELS:
        try:
            ctx = pw.chromium.launch_persistent_context(
                str(PROFILE_DIR / (channel or "chromium")),
                channel=channel,
                headless=False,
                locale="ru-RU",
                viewport={"width": 1280, "height": 900},
            )
            log(f"Браузер: {channel or 'chromium (Playwright)'}")
            return ctx
        except PlaywrightError as e:
            last_err = e
    raise last_err


def _scroll_loop(ctx, start_url, stop, log) -> Iterator[dict]:
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    pending = []

    def on_response(resp):
        if SEARCH_API_MARK in resp.url and (CATALOG_MARK in resp.url or FILTERS_MARK in resp.url):
            pending.append(resp)

    page.on("response", on_response)
    log("Открываю страницу Wildberries…")
    page.goto(start_url, wait_until="domcontentloaded", timeout=60_000)

    started = time.monotonic()
    got_first = False
    warned = False
    idle = 0

    while not stop.is_set():
        batch = {"products": [], "subjects": {}, "images": {}, "pages": 0, "errors": []}
        last_page_empty = False

        while pending:
            resp = pending.pop(0)
            if resp.status != 200:
                batch["errors"].append(resp.status)
                continue
            try:
                data = resp.json()
            except Exception:
                batch["errors"].append("неверный JSON")
                continue
            if CATALOG_MARK in resp.url:
                products = data.get("products") or (data.get("data") or {}).get("products") or []
                batch["products"].extend(products)
                batch["pages"] += 1
                last_page_empty = not products
            else:
                for flt in (data.get("data") or {}).get("filters") or []:
                    if flt.get("key") == "xsubject":
                        for item in flt.get("items") or []:
                            batch["subjects"][item["id"]] = item.get("name")

        try:
            batch["images"] = page.evaluate(_JS_IMAGES)
        except PlaywrightError:
            pass  # страница могла перезагрузиться; картинки возьмём на следующем шаге

        if batch["pages"]:
            got_first = True
            idle = 0
        elif got_first:
            idle += 1

        yield batch

        if got_first and (last_page_empty or idle >= IDLE_ROUNDS_LIMIT):
            log("Выдача закончилась.")
            return

        waited = time.monotonic() - started
        if not got_first:
            if waited > FIRST_PAGE_TIMEOUT and not warned:
                warned = True
                log(
                    "Сайт пока не отдал выдачу. Если в окне браузера показана проверка — "
                    "пройдите её вручную, парсер подождёт."
                )
            if waited > FIRST_PAGE_TIMEOUT + MANUAL_CHECK_TIMEOUT:
                raise ScrapeError(
                    "Wildberries не вернул результаты: страница не загрузилась, "
                    "доступ ограничен или проверка не пройдена."
                )
            page.wait_for_timeout(1000)
            continue

        # Прокрутка колесом мыши подгружает следующую страницу выдачи.
        page.mouse.move(640, 450)
        page.mouse.wheel(0, 4000)
        page.wait_for_timeout(int(random.uniform(*SCROLL_PAUSE) * 1000))
