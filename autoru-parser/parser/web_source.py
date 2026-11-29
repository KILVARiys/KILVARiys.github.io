"""Источник «сайт Auto.ru через браузер» (Selenium + Chrome/Edge). API не требуется.

Правила, которые соблюдает источник:
* открываются только страницы, разрешённые robots.txt для обычных ботов: выдача без
  параметров (/moskva/cars/bmw/all/) и страницы объявлений. URL с «?» (пагинация,
  сортировка, фильтры цены в запросе) robots.txt запрещает — они не используются;
* чтобы собрать больше одной страницы, парсер переходит по ссылкам на разделы
  (модели внутри марки, марки внутри категории), которые сам сайт показывает в выдаче;
* пауза между загрузками страниц (WEB_MIN_INTERVAL, по умолчанию 3 с);
* CAPTCHA не обходится. В видимом режиме браузера её можно пройти вручную,
  в фоновом режиме сбор останавливается с понятным сообщением;
* автоматизация не маскируется, прокси не используются.
"""
from __future__ import annotations

import logging
import time
from collections import deque
from typing import Any, Protocol

import config
from parser.slugs import CATEGORY_PATHS, mark_slug, region_slug, slugify
from parser.source import (Capabilities, DataSource, Page, RateLimiter, SourceError, SourceNotConfigured,
                           SourceUnavailable)
from parser.web_parser import is_captcha, listing_links, parse_card, parse_listing
from services.filters import SearchFilters

log = logging.getLogger(__name__)
BASE_URL = "https://auto.ru"
LISTING_READY = "[class^='ListingItemUniversal-'], .ListingItem, .CardHead, h1"


class SourceBlocked(SourceUnavailable):
    """Сайт показал CAPTCHA / ограничил доступ."""


class Fetcher(Protocol):
    def get(self, url: str) -> tuple[str, str]: ...   # → (итоговый URL, HTML)
    def close(self) -> None: ...


class SeleniumFetcher:
    """Обычный Chrome/Edge под управлением Selenium. Драйвер подбирает Selenium Manager."""

    def __init__(self, browser: str | None = None, headless: bool | None = None, timeout: float | None = None,
                 captcha_wait: float | None = None):
        self.browser = (browser or config.BROWSER).lower()
        self.headless = config.BROWSER_HEADLESS if headless is None else headless
        self.timeout = timeout or config.PAGE_LOAD_TIMEOUT
        self.captcha_wait = config.CAPTCHA_WAIT_SEC if captcha_wait is None else captcha_wait
        self._driver = None

    def _make_driver(self):
        try:
            from selenium import webdriver
        except ImportError as exc:  # pragma: no cover
            raise SourceNotConfigured("Не установлен selenium: pip install -r requirements.txt") from exc
        opts = webdriver.EdgeOptions() if self.browser == "edge" else webdriver.ChromeOptions()
        if self.headless:
            opts.add_argument("--headless=new")
        opts.add_argument("--window-size=1400,1000")
        opts.add_argument("--lang=ru-RU")
        opts.page_load_strategy = "eager"
        try:
            driver = webdriver.Edge(options=opts) if self.browser == "edge" else webdriver.Chrome(options=opts)
        except Exception as exc:
            raise SourceNotConfigured(
                f"Не удалось запустить браузер {self.browser}: {str(exc).splitlines()[0][:200]}. "
                "Установите Google Chrome или укажите BROWSER=edge в .env.") from exc
        driver.set_page_load_timeout(self.timeout)
        return driver

    def get(self, url: str) -> tuple[str, str]:
        from selenium.common.exceptions import TimeoutException, WebDriverException
        from selenium.webdriver.common.by import By
        from selenium.webdriver.support import expected_conditions as ec
        from selenium.webdriver.support.ui import WebDriverWait

        if self._driver is None:
            self._driver = self._make_driver()
        d = self._driver
        try:
            d.get(url)
            WebDriverWait(d, self.timeout).until(
                lambda drv: is_captcha(drv.page_source, drv.current_url)
                or ec.presence_of_element_located((By.CSS_SELECTOR, LISTING_READY))(drv))
        except TimeoutException as exc:
            raise SourceUnavailable(f"Страница не загрузилась за {self.timeout:.0f} с: {url}") from exc
        except WebDriverException as exc:
            raise SourceUnavailable(f"Ошибка браузера: {str(exc).splitlines()[0][:200]}") from exc

        if is_captcha(d.page_source, d.current_url):
            if self.headless or self.captcha_wait <= 0:
                raise SourceBlocked(
                    "Auto.ru показал проверку «Я не робот». Парсер её не обходит. Увеличьте WEB_MIN_INTERVAL "
                    "или включите BROWSER_HEADLESS=false и пройдите проверку вручную в открывшемся окне.")
            log.warning("CAPTCHA: ожидаю ручного прохождения до %s с", self.captcha_wait)
            deadline = time.monotonic() + self.captcha_wait
            while time.monotonic() < deadline and is_captcha(d.page_source, d.current_url):
                time.sleep(2)
            if is_captcha(d.page_source, d.current_url):
                raise SourceBlocked("Проверка «Я не робот» не пройдена — сбор остановлен.")
        # плавная прокрутка: сайт подгружает фото карточек только при появлении в окне
        try:
            height = d.execute_script("return document.body.scrollHeight") or 0
            for y in range(0, int(height), 900):
                d.execute_script("window.scrollTo(0, arguments[0])", y)
                time.sleep(0.25)
        except WebDriverException:
            pass
        return d.current_url, d.page_source

    def close(self) -> None:
        if self._driver is not None:
            try:
                self._driver.quit()
            finally:
                self._driver = None


class AutoruWebSource(DataSource):
    name = "autoru_web"
    title = "Сайт Auto.ru (браузер Selenium)"
    capabilities = Capabilities(
        public_search=True, seller_rating=True, catalog=False,
        note=("Данные берутся с публичных страниц auto.ru в рамках robots.txt: выдача без параметров "
              "и страницы объявлений. Фильтры цены, года, пробега применяются после загрузки. "
              "Рейтинг продавца сайт показывает только у дилеров; число отзывов не показывается."),
    )

    # Один лимитер на процесс: параллельные мониторинги не ускоряют обращения к сайту
    shared_limiter = RateLimiter(config.WEB_MIN_INTERVAL)

    def __init__(self, fetcher: Fetcher | None = None, min_interval: float | None = None, **kwargs):
        super().__init__(min_interval=0, **kwargs)
        self.limiter = RateLimiter(min_interval) if min_interval is not None else self.shared_limiter
        self.fetcher: Fetcher = fetcher or SeleniumFetcher()
        self._queue: deque[str] = deque()
        self._visited: set[str] = set()
        self._ctx: dict[str, Any] = {}

    def is_configured(self) -> bool:
        return True

    # --- построение URL (только путь, без «?») ---
    def _plan(self, f: SearchFilters) -> None:
        cat = CATEGORY_PATHS.get(f.category, "cars")
        region, region_label = region_slug(f.region)
        mark = mark_slug(f.mark) if f.mark else None
        model = slugify(f.model) if f.model else None
        self._ctx = {"cat": cat, "region": region, "region_label": region_label or (
            f.region.strip() if region != "rossiya" else None), "mark": mark, "model": model,
            "model_query": (f.model or "").strip().lower(), "expanded": False}
        self._queue = deque([self._url(region, cat, mark)])
        self._visited = set()

    @staticmethod
    def _url(region: str, cat: str, mark: str | None = None, model: str | None = None) -> str:
        path = "/".join(p for p in (region, cat, mark, model) if p)
        url = f"{BASE_URL}/{path}/all/"
        assert "?" not in url
        return url

    def _expand(self, html: str) -> None:
        """Добавляет в очередь вложенные разделы, показанные на странице (только один раз)."""
        c = self._ctx
        if c["expanded"]:
            return
        c["expanded"] = True
        links = listing_links(html, c["region"], c["cat"], c["mark"])
        if c["mark"] and c["model_query"]:
            q = c["model_query"]
            exact = [s for s, name in links if s == c["model"] or name.lower() == q]
            partial = [s for s, name in links if s not in exact and (q in name.lower() or name.lower() in q
                                                                    or s in q.replace(" ", ""))]
            # «530i» не совпадает ни с одной моделью — тогда обходим все модели марки
            chosen = exact or partial or [s for s, _ in links]
        else:
            chosen = [s for s, _ in links]
        for slug in chosen:
            url = self._url(c["region"], c["cat"], c["mark"], slug) if c["mark"] else self._url(c["region"], c["cat"], slug)
            if url not in self._visited:
                self._queue.append(url)

    def _load(self, url: str) -> str:
        self.limiter.wait()
        log.info("Загрузка %s", url)
        final_url, html = self.fetcher.get(url)
        self._visited.add(url)
        if is_captcha(html, final_url):
            raise SourceBlocked("Auto.ru показал проверку «Я не робот». Сбор остановлен.")
        return html

    def fetch_page(self, filters: SearchFilters, page: int, page_size: int) -> Page:
        if page == 1:
            self._plan(filters)
        if not self._queue:
            return Page(offers=[], page=page, more=False)
        url = self._queue.popleft()
        html = self._load(url)
        offers, failed = parse_listing(html)
        if failed:
            log.warning("%s: не удалось разобрать карточек: %s", url, failed)
        self._expand(html)
        for o in offers:
            if self._ctx.get("region_label"):
                o["region"] = self._ctx["region_label"]  # сайт уже отфильтровал по региону
        return Page(offers=offers, page=page, more=bool(self._queue))

    def enrich(self, offer: dict[str, Any]) -> dict[str, Any]:
        """Догружает карточку объявления: владельцы, состояние, дата публикации, VIN."""
        if not offer.get("url"):
            return offer
        try:
            details = parse_card(self._load(offer["url"]))
        except SourceBlocked:
            raise
        except SourceError as exc:
            log.warning("Карточка %s не загружена: %s", offer["url"], exc)
            return offer
        for key, value in details.items():
            if value is not None and (offer.get(key) is None or key in {"owners", "condition", "published_at"}):
                offer[key] = value
        return offer

    def close(self) -> None:
        self.fetcher.close()
