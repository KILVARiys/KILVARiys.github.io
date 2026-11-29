"""Источники данных.

Интерфейс и фильтры работают только с абстракцией DataSource, поэтому
источник можно заменить, не трогая остальной код.

* AutoruApiSource — официальный API Авто.ру (https://yandex.ru/dev/autoru/doc/ru/).
  Документированные методы, которые здесь используются:
    GET /user/offers/{category}         — объявления аккаунта, к которому выдан доступ
    GET /search/{category}/breadcrumbs  — каталог марок/моделей
  Метода поиска по чужим публичным объявлениям в официальном API нет.
* ProviderSource — авторизованный сторонний поставщик, отдающий объявления в
  JSON (формат объявления как у Авто.ру). Контракт описан в README.
"""
from __future__ import annotations

import logging
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import requests

import config
from services.filters import SearchFilters

log = logging.getLogger(__name__)


class SourceError(Exception):
    """Базовая ошибка источника. Сообщение показывается пользователю."""


class SourceNotConfigured(SourceError):
    pass


class SourceAuthError(SourceError):
    pass


class SourceUnavailable(SourceError):
    pass


@dataclass
class Page:
    offers: list[dict[str, Any]]
    page: int
    total_pages: int | None = None
    total_offers: int | None = None
    more: bool | None = None   # источник сам знает, есть ли продолжение

    @property
    def has_next(self) -> bool:
        if self.more is not None:
            return self.more
        if not self.offers:
            return False
        return self.total_pages is None or self.page < self.total_pages


@dataclass(frozen=True)
class Capabilities:
    public_search: bool       # ищет по всем публичным объявлениям площадки
    seller_rating: bool       # источник может отдавать рейтинг продавца
    catalog: bool             # умеет отдавать список марок/моделей
    note: str = ""


class RateLimiter:
    """Минимальный интервал между запросами (потокобезопасно)."""

    def __init__(self, min_interval: float):
        self.min_interval = min_interval
        self._last = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            delay = self._last + self.min_interval - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            self._last = time.monotonic()


class DataSource(ABC):
    name: str = "base"
    title: str = "Источник"
    capabilities = Capabilities(False, False, False)

    def __init__(self, session: requests.Session | None = None, timeout: float | None = None,
                 min_interval: float | None = None, max_retries: int | None = None):
        self.session = session or requests.Session()
        self.timeout = config.REQUEST_TIMEOUT if timeout is None else timeout
        self.max_retries = config.MAX_RETRIES if max_retries is None else max_retries
        self.limiter = RateLimiter(config.MIN_REQUEST_INTERVAL if min_interval is None else min_interval)

    # --- обязательные методы ---
    @abstractmethod
    def is_configured(self) -> bool: ...

    @abstractmethod
    def fetch_page(self, filters: SearchFilters, page: int, page_size: int) -> Page: ...

    # --- необязательные ---
    def get_marks(self, category: str) -> list[dict[str, str]]:
        return []

    def get_models(self, category: str, mark_id: str) -> list[dict[str, str]]:
        return []

    def config_hint(self) -> str:
        return ""

    def enrich(self, offer: dict[str, Any]) -> dict[str, Any]:
        """Догрузка подробностей объявления (если источник умеет)."""
        return offer

    def close(self) -> None:
        """Освобождение ресурсов (браузер и т.п.)."""

    # --- HTTP ---
    def _headers(self) -> dict[str, str]:
        return {"Accept": "application/json"}

    def _request(self, method: str, url: str, **kwargs) -> Any:
        if not self.is_configured():
            raise SourceNotConfigured(self.config_hint())
        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            self.limiter.wait()
            try:
                resp = self.session.request(method, url, headers=self._headers(), timeout=self.timeout, **kwargs)
            except requests.Timeout as exc:
                last_error = SourceUnavailable(f"Источник не ответил за {self.timeout:.0f} с")
                log.warning("Тайм-аут %s %s (попытка %s): %s", method, url, attempt, exc)
            except requests.ConnectionError as exc:
                last_error = SourceUnavailable("Нет соединения с источником данных")
                log.warning("Ошибка соединения %s %s (попытка %s): %s", method, url, attempt, exc)
            else:
                status = resp.status_code
                if status in (401, 403):
                    raise SourceAuthError(
                        f"Доступ запрещён (HTTP {status}). Проверьте токен и сессию в .env. {self.config_hint()}")
                if status == 429 or status >= 500:
                    last_error = SourceUnavailable(f"Источник временно недоступен (HTTP {status})")
                    log.warning("HTTP %s от %s (попытка %s)", status, url, attempt)
                    retry_after = resp.headers.get("Retry-After", "")
                    if retry_after.isdigit() and attempt < self.max_retries:
                        time.sleep(min(int(retry_after), 60))
                        continue
                elif status >= 400:
                    raise SourceError(f"Источник отклонил запрос (HTTP {status}): {resp.text[:200]}")
                else:
                    try:
                        return resp.json()
                    except ValueError as exc:
                        raise SourceError("Источник вернул ответ не в формате JSON") from exc
            if attempt < self.max_retries:
                time.sleep(min(2 ** attempt, 10))
        assert last_error is not None
        raise last_error


# Категории официального API. В документации пример только для «cars»;
# «moto» и «trucks» соответствуют путям /search/moto|trucks/breadcrumbs.
API_CATEGORY = {"cars": "cars", "moto": "moto", "trucks": "trucks"}


class AutoruApiSource(DataSource):
    name = "autoru_api"
    title = "Официальный API Авто.ру"
    capabilities = Capabilities(
        public_search=False, seller_rating=False, catalog=True,
        note=("Официальный API отдаёт только объявления аккаунта (дилера/агентства), "
              "к которому выдан токен, и каталог марок. Поиска по всем объявлениям площадки "
              "и рейтинга продавцов в нём нет."),
    )

    def __init__(self, token: str | None = None, session_id: str | None = None, dealer_id: str | None = None,
                 base_url: str | None = None, **kwargs):
        super().__init__(**kwargs)
        self.token = config.AUTORU_API_TOKEN if token is None else token
        self.session_id = config.AUTORU_SESSION_ID if session_id is None else session_id
        self.dealer_id = config.AUTORU_DEALER_ID if dealer_id is None else dealer_id
        self.base_url = (base_url or config.AUTORU_API_URL).rstrip("/")

    def is_configured(self) -> bool:
        return bool(self.token)

    def config_hint(self) -> str:
        return ("Укажите AUTORU_API_TOKEN (выдаёт менеджер Авто.ру) и AUTORU_SESSION_ID "
                "(POST /auth/login) в файле .env.")

    def _headers(self) -> dict[str, str]:
        h = {"Accept": "application/json", "x-authorization": self.token}
        if self.session_id:
            h["x-session-id"] = self.session_id
        if self.dealer_id:
            h["x-dealer-id"] = self.dealer_id
        return h

    def fetch_page(self, filters: SearchFilters, page: int, page_size: int) -> Page:
        category = API_CATEGORY.get(filters.category, "cars")
        params: dict[str, Any] = {"page": page, "page_size": page_size}
        # price_from / price_to — документированные параметры метода
        if filters.price_min is not None:
            params["price_from"] = filters.price_min
        if filters.price_max is not None:
            params["price_to"] = filters.price_max
        data = self._request("GET", f"{self.base_url}/user/offers/{category}", params=params)
        offers = data.get("offers") or []
        pag = data.get("pagination") or {}
        return Page(offers=offers, page=page,
                    total_pages=_to_int(pag.get("total_page_count")),
                    total_offers=_to_int(pag.get("total_offers_count")))

    def _breadcrumbs(self, category: str, lookup: str | None) -> list[dict]:
        cat = API_CATEGORY.get(category, "cars")
        params = {"bc_lookup": lookup} if lookup else None
        data = self._request("GET", f"{self.base_url}/search/{cat}/breadcrumbs", params=params)
        return data.get("breadcrumbs") or []

    def _level_entities(self, crumbs: list[dict], level: str) -> list[dict[str, str]]:
        for crumb in crumbs:
            if crumb.get("meta_level") == level:
                return sorted(
                    ({"id": str(e.get("id")), "name": e.get("name") or str(e.get("id"))}
                     for e in crumb.get("entities") or [] if e.get("id")),
                    key=lambda e: e["name"].lower())
        return []

    def get_marks(self, category: str) -> list[dict[str, str]]:
        return self._level_entities(self._breadcrumbs(category, None), "MARK_LEVEL")

    def get_models(self, category: str, mark_id: str) -> list[dict[str, str]]:
        return self._level_entities(self._breadcrumbs(category, mark_id), "MODEL_LEVEL")


class ProviderSource(DataSource):
    """Сторонний поставщик с законным доступом к данным Авто.ру.

    Ожидается GET PROVIDER_URL с параметрами фильтра → JSON
    {"offers": [...], "pagination": {"total_page_count": N}} или просто [...].
    Если у вашего поставщика другие имена параметров — поменяйте build_params().
    """
    name = "provider"
    title = "Сторонний поставщик данных"
    capabilities = Capabilities(
        public_search=True, seller_rating=True, catalog=False,
        note="Набор полей (в т.ч. рейтинг продавца) зависит от тарифа поставщика.",
    )

    def __init__(self, url: str | None = None, token: str | None = None, **kwargs):
        super().__init__(**kwargs)
        self.url = config.PROVIDER_URL if url is None else url
        self.token = config.PROVIDER_TOKEN if token is None else token

    def is_configured(self) -> bool:
        return bool(self.url)

    def config_hint(self) -> str:
        return "Укажите PROVIDER_URL и PROVIDER_TOKEN поставщика данных в файле .env."

    def _headers(self) -> dict[str, str]:
        h = {"Accept": "application/json"}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        return h

    @staticmethod
    def build_params(f: SearchFilters, page: int, page_size: int) -> dict[str, Any]:
        raw = {
            "category": f.category, "mark": f.mark, "model": f.model,
            "price_from": f.price_min, "price_to": f.price_max,
            "year_from": f.year_min, "year_to": f.year_max,
            "km_age_from": f.mileage_min, "km_age_to": f.mileage_max,
            "region": f.region, "seller_type": f.seller_type,
            "page": page, "page_size": page_size,
        }
        return {k: v for k, v in raw.items() if v not in (None, "")}

    def fetch_page(self, filters: SearchFilters, page: int, page_size: int) -> Page:
        data = self._request("GET", self.url, params=self.build_params(filters, page, page_size))
        if isinstance(data, list):
            return Page(offers=data, page=page, total_pages=page if len(data) < page_size else None)
        pag = data.get("pagination") or {}
        return Page(offers=data.get("offers") or [], page=page,
                    total_pages=_to_int(pag.get("total_page_count")),
                    total_offers=_to_int(pag.get("total_offers_count")))


SOURCES: dict[str, type[DataSource]] = {
    AutoruApiSource.name: AutoruApiSource,
    ProviderSource.name: ProviderSource,
}


def get_source(name: str | None = None) -> DataSource:
    name = (name or config.DATA_SOURCE).lower()
    if name == "autoru_web":
        from parser.web_source import AutoruWebSource  # импорт здесь: модуль сам зависит от source.py
        return AutoruWebSource()
    if name not in SOURCES:
        raise SourceNotConfigured(
            f"Неизвестный источник DATA_SOURCE={name}. Доступно: autoru_web, {', '.join(SOURCES)}")
    return SOURCES[name]()


def _to_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
