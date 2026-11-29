"""Сбор объявлений: постраничная загрузка → нормализация → дедупликация → фильтры."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import config
from parser.normalizer import normalize_offer
from parser.source import DataSource, SourceError
from services.filters import SearchFilters, matches

log = logging.getLogger(__name__)

ProgressCallback = Callable[[dict[str, Any]], None]


@dataclass
class CollectResult:
    offers: list[dict[str, Any]] = field(default_factory=list)
    received: int = 0            # получено от источника (после дедупликации)
    skipped: int = 0             # не удалось обработать
    pages: int = 0
    elapsed: float = 0.0
    status: str = "idle"         # done | stopped | error | partial
    error: str | None = None

    @property
    def unique_sellers(self) -> int:
        return len({o["seller_name"] for o in self.offers if o.get("seller_name")})


def collect(source: DataSource, filters: SearchFilters, stop_event: threading.Event | None = None,
            on_progress: ProgressCallback | None = None, page_size: int | None = None,
            max_pages: int | None = None) -> CollectResult:
    page_size = page_size or config.PAGE_SIZE
    max_pages = max_pages or config.MAX_PAGES
    limit = max(1, int(filters.limit))
    result = CollectResult(status="running")
    seen: set[str] = set()
    started = time.monotonic()

    def report(msg: str) -> None:
        result.elapsed = time.monotonic() - started
        if on_progress:
            on_progress({"message": msg, "received": result.received, "matched": len(result.offers),
                         "limit": limit, "page": result.pages, "elapsed": result.elapsed})

    need_details = filters.fetch_details or filters.owners_max is not None
    page = 1
    try:
        while page <= max_pages:
            if stop_event is not None and stop_event.is_set():
                result.status = "stopped"
                break
            report(f"Загрузка страницы {page}…")
            batch = source.fetch_page(filters, page, page_size)
            result.pages = page
            for raw in batch.offers:
                try:
                    offer = normalize_offer(raw, filters.category)
                except Exception as exc:  # одно плохое объявление не останавливает сбор
                    result.skipped += 1
                    log.warning("Не удалось обработать объявление: %s", exc)
                    continue
                if offer["id"] in seen:
                    continue
                seen.add(offer["id"])
                result.received += 1
                if not matches(offer, filters, skip_owners=need_details):
                    continue
                if need_details:
                    if stop_event is not None and stop_event.is_set():
                        break
                    report(f"Карточка объявления {offer['id']}…")
                    offer = source.enrich(offer)
                    if not matches(offer, filters):
                        continue
                result.offers.append(offer)
                if len(result.offers) >= limit:
                    break
            if len(result.offers) >= limit or not batch.has_next:
                result.status = "done"
                break
            page += 1
        else:
            result.status = "done"
    except SourceError as exc:
        result.error = str(exc)
        result.status = "partial" if result.offers else "error"
        log.error("Ошибка источника на странице %s: %s", page, exc)
    finally:
        try:
            source.close()
        except Exception:  # закрытие браузера не должно ронять сбор
            log.exception("Не удалось закрыть источник")
    result.elapsed = time.monotonic() - started
    report({"done": "Готово", "stopped": "Остановлено пользователем"}.get(result.status, result.error or ""))
    log.info("Сбор завершён: статус=%s, получено=%s, подходит=%s, пропущено=%s, %.1f с",
             result.status, result.received, len(result.offers), result.skipped, result.elapsed)
    return result
