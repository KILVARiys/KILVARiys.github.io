"""Мониторинг новых объявлений.

* Первая проверка — базовая: текущие объявления запоминаются, но не считаются
  новыми (если при создании не выбрано «считать новыми сразу»).
* Новое объявление — ID, которого ещё нет в detected_offers для этого мониторинга.
* Ошибка источника не создаёт новых объявлений: проверка помечается как ошибочная.
* Расписание хранится в SQLite, поэтому после перезапуска восстанавливается.

Запуск без интерфейса:  python -m services.monitoring
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import Callable

from apscheduler.schedulers.background import BackgroundScheduler

import config
from database.db import Database
from parser.collector import collect
from parser.source import DataSource, get_source
from services.filters import SearchFilters

log = logging.getLogger(__name__)


@dataclass
class CheckResult:
    monitor_id: int
    status: str            # ok | baseline | error | partial
    received: int = 0
    matched: int = 0
    new_count: int = 0
    error: str | None = None


class MonitorService:
    def __init__(self, db: Database, source_factory: Callable[[], DataSource] = get_source):
        self.db = db
        self.source_factory = source_factory
        self._locks: dict[int, threading.Lock] = {}
        self._guard = threading.Lock()

    def create(self, name: str, filters: SearchFilters, interval_minutes: int, notify_first: bool = False) -> int:
        errors = filters.validate()
        if errors:
            raise ValueError("; ".join(errors))
        if not name.strip():
            raise ValueError("Укажите название мониторинга")
        interval = max(int(interval_minutes), config.MIN_MONITOR_INTERVAL_MIN)
        mid = self.db.create_monitor(name.strip(), filters, interval, notify_first)
        log.info("Создан мониторинг #%s «%s», интервал %s мин", mid, name, interval)
        return mid

    def _lock_for(self, monitor_id: int) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(monitor_id, threading.Lock())

    def run_check(self, monitor_id: int, stop_event: threading.Event | None = None) -> CheckResult:
        lock = self._lock_for(monitor_id)
        if not lock.acquire(blocking=False):
            return CheckResult(monitor_id, "skipped", error="Проверка уже выполняется")
        try:
            return self._run_check(monitor_id, stop_event)
        finally:
            lock.release()

    def _run_check(self, monitor_id: int, stop_event: threading.Event | None) -> CheckResult:
        monitor = self.db.get_monitor(monitor_id)
        if monitor is None:
            return CheckResult(monitor_id, "error", error="Мониторинг не найден")
        check_id = self.db.start_check(monitor_id)
        try:
            result = collect(self.source_factory(), monitor.filters, stop_event=stop_event)
        except Exception as exc:  # источник не создан, сеть и т.п.
            log.exception("Проверка мониторинга #%s упала", monitor_id)
            result = None
            error = str(exc)
        else:
            error = result.error

        if result is None or result.status == "error":
            # Источник недоступен — ничего не добавляем, чтобы не создать фиктивные «новые»
            self.db.finish_check(check_id, "error", error=error)
            self.db.update_monitor_status(monitor_id, "error", error)
            return CheckResult(monitor_id, "error", error=error)

        is_baseline = not monitor.baseline_done and not monitor.notify_first
        added = self.db.add_detected(monitor_id, result.offers, check_id, is_new=not is_baseline)
        # При остановке/частичной ошибке полученные объявления всё равно сохраняются
        status = "baseline" if is_baseline else {"partial": "partial", "stopped": "stopped"}.get(result.status, "ok")
        new_count = 0 if is_baseline else added
        self.db.finish_check(check_id, status, result.received, len(result.offers), new_count, error)
        self.db.update_monitor_status(monitor_id, status, error, baseline_done=True)
        log.info("Мониторинг #%s: статус=%s, подходит=%s, новых=%s", monitor_id, status, len(result.offers), new_count)
        return CheckResult(monitor_id, status, result.received, len(result.offers), new_count, error)


class MonitorScheduler:
    """Периодический запуск проверок через APScheduler."""

    def __init__(self, service: MonitorService):
        self.service = service
        self.scheduler = BackgroundScheduler(job_defaults={"coalesce": True, "max_instances": 1,
                                                           "misfire_grace_time": 300})
        self._stop = threading.Event()

    @staticmethod
    def _job_id(monitor_id: int) -> str:
        return f"monitor-{monitor_id}"

    def start(self) -> None:
        if not self.scheduler.running:
            self.scheduler.start()
            log.info("Планировщик мониторинга запущен")
        self.sync()

    def sync(self) -> None:
        """Приводит задачи планировщика в соответствие с БД (восстановление после рестарта)."""
        active = {m.id: m for m in self.service.db.list_monitors(active_only=True)}
        for job in self.scheduler.get_jobs():
            mid = int(job.id.split("-")[1])
            if mid not in active:
                job.remove()
        for mid, m in active.items():
            job = self.scheduler.get_job(self._job_id(mid))
            interval = max(m.interval_minutes, config.MIN_MONITOR_INTERVAL_MIN)
            if job is None:
                self.scheduler.add_job(self.service.run_check, "interval", minutes=interval,
                                       args=[mid, self._stop], id=self._job_id(mid), replace_existing=True)
            elif job.trigger.interval.total_seconds() != interval * 60:
                job.reschedule("interval", minutes=interval)

    def next_run(self, monitor_id: int):
        job = self.scheduler.get_job(self._job_id(monitor_id))
        return job.next_run_time if job else None

    def shutdown(self) -> None:
        self._stop.set()
        if self.scheduler.running:
            self.scheduler.shutdown(wait=True)
        log.info("Планировщик мониторинга остановлен")


def main() -> None:
    import signal

    config.setup_logging()
    service = MonitorService(Database())
    scheduler = MonitorScheduler(service)
    scheduler.start()
    for m in service.db.list_monitors(active_only=True):
        if m.last_check_at is None:
            service.run_check(m.id)
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    log.info("Мониторинг работает. Ctrl+C — остановка.")
    while not stop.wait(30):
        scheduler.sync()
    scheduler.shutdown()


if __name__ == "__main__":
    main()
