"""Фоновая задача парсинга: поток, прогресс, остановка."""

import threading
import time
from dataclasses import dataclass, field

import requests

from .browser import ScrapeError, iter_listing
from .config import MAX_SCAN
from .filters import Filters, matches
from .products import parse_product
from .subjects import fetch_subject_name


@dataclass
class JobState:
    status: str = "idle"           # running | done | stopped | error
    message: str = ""
    scanned: int = 0               # уникальных товаров просмотрено
    duplicates: int = 0
    pages: int = 0
    errors: int = 0
    started_at: float = 0.0
    finished_at: float = 0.0
    log: list[str] = field(default_factory=list)

    @property
    def elapsed(self) -> float:
        end = self.finished_at or time.time()
        return end - self.started_at if self.started_at else 0.0


class ScrapeJob:
    def __init__(self, start_url: str, filters: Filters, limit: int):
        self.start_url = start_url
        self.filters = filters
        self.limit = limit
        # Сколько товаров максимум просмотреть ради `limit` подходящих.
        self.scan_cap = min(MAX_SCAN, max(limit * 10, 1000))
        self.state = JobState()
        self.products: dict[int, dict] = {}
        self.matched: list[int] = []
        self.subjects: dict[int, str] = {}
        self._images: dict[int, str] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    # --- управление ---
    def start(self) -> None:
        self.state.status = "running"
        self.state.started_at = time.time()
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._log("Остановка по запросу пользователя…")

    @property
    def running(self) -> bool:
        return self._thread.is_alive()

    def results(self) -> list[dict]:
        with self._lock:
            return [self.products[i] for i in self.matched[: self.limit]]

    # --- внутреннее ---
    def _log(self, msg: str) -> None:
        with self._lock:
            self.state.message = msg
            self.state.log.append(time.strftime("%H:%M:%S ") + msg)

    def _run(self) -> None:
        try:
            self._collect()
            if not self._stop.is_set():
                self._fill_categories()
            with self._lock:
                found = min(len(self.matched), self.limit)
                if self._stop.is_set():
                    self.state.status = "stopped"
                    self.state.message = f"Остановлено. Подходящих товаров: {found}"
                else:
                    self.state.status = "done"
                    self.state.message = f"Готово. Подходящих товаров: {found}"
        except ScrapeError as e:
            self._fail(str(e))
        except Exception as e:  # неожиданная ошибка не должна «повесить» интерфейс
            self._fail(f"Непредвиденная ошибка: {e}")
        finally:
            self.state.finished_at = time.time()

    def _fail(self, msg: str) -> None:
        with self._lock:
            self.state.status = "error"
            self.state.message = msg
            self.state.log.append(time.strftime("%H:%M:%S ") + "Ошибка: " + msg)

    def _collect(self) -> None:
        finishing = 0  # доп. прокрутки, чтобы карточки с фото успели отрисоваться
        for batch in iter_listing(self.start_url, self._stop, self._log):
            with self._lock:
                self.subjects.update(batch["subjects"])
                self._images.update({int(k): v for k, v in batch["images"].items()})
                self.state.pages += batch["pages"]
                self.state.errors += len(batch["errors"])
                for raw in batch["products"]:
                    p = parse_product(raw)
                    if p is None:
                        continue
                    if p["id"] in self.products:          # дубликат по артикулу
                        self.state.duplicates += 1
                        continue
                    self.products[p["id"]] = p
                    self.state.scanned += 1
                    if matches(p, self.filters):
                        self.matched.append(p["id"])
                for nm_id, img in self._images.items():
                    if nm_id in self.products and not self.products[nm_id]["image"]:
                        self.products[nm_id]["image"] = img
                scanned, found = self.state.scanned, len(self.matched)
                no_image = any(
                    not self.products[i]["image"] for i in self.matched[: self.limit]
                )

            if self._stop.is_set():
                return
            if finishing:
                finishing -= 1
                if not no_image or finishing == 0:
                    return
                continue
            if batch["errors"]:
                self._log(f"Сервер вернул ошибки: {batch['errors']} — сайт повторит запрос")
            if batch["pages"]:
                self._log(f"Страниц: {self.state.pages}, просмотрено: {scanned}, подходит: {found}")
            done = found >= self.limit or scanned >= self.scan_cap
            if found >= self.limit:
                self._log("Набрано нужное количество товаров.")
            elif scanned >= self.scan_cap:
                self._log(f"Достигнут лимит просмотра ({self.scan_cap} товаров).")
            if done:
                if not no_image:
                    return
                finishing = 5
                self._log("Догружаю фото последних карточек…")

    def _fill_categories(self) -> None:
        """Подставить названия категорий для найденных товаров."""
        items = self.results()
        missing: dict[int, str | None] = {}
        for p in items:
            sid = p["subject_id"]
            if sid and sid not in self.subjects and sid not in missing:
                missing[sid] = p["image"]
        if missing:
            self._log(f"Уточняю названия категорий ({len(missing)})…")
            with requests.Session() as s:
                for sid, image in missing.items():
                    if self._stop.is_set():
                        break
                    name = fetch_subject_name(image, s)
                    if name:
                        with self._lock:
                            self.subjects[sid] = name
        with self._lock:
            for p in items:
                p["category"] = self.subjects.get(p["subject_id"])
