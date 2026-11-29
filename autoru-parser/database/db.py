"""Тонкий слой работы с SQLite (без ORM)."""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

import config
from database.models import SCHEMA, Monitor
from services.filters import SearchFilters


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class Database:
    def __init__(self, path: Path | str | None = None):
        self.path = Path(path or config.DB_PATH)
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False, timeout=30)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.executescript(SCHEMA)

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def close(self) -> None:
        self._conn.close()

    # --- мониторинги ---
    def create_monitor(self, name: str, filters: SearchFilters, interval_minutes: int,
                       notify_first: bool = False) -> int:
        with self.tx() as c:
            cur = c.execute(
                "INSERT INTO monitors(name, filters_json, interval_minutes, notify_first, created_at) "
                "VALUES (?,?,?,?,?)",
                (name, json.dumps(filters.to_dict(), ensure_ascii=False), interval_minutes, int(notify_first), now()))
            return int(cur.lastrowid)

    def get_monitor(self, monitor_id: int) -> Monitor | None:
        row = self._conn.execute("SELECT * FROM monitors WHERE id=?", (monitor_id,)).fetchone()
        return Monitor.from_row(row) if row else None

    def list_monitors(self, active_only: bool = False) -> list[Monitor]:
        sql = "SELECT * FROM monitors" + (" WHERE is_active=1" if active_only else "") + " ORDER BY id"
        return [Monitor.from_row(r) for r in self._conn.execute(sql).fetchall()]

    def set_active(self, monitor_id: int, active: bool) -> None:
        with self.tx() as c:
            c.execute("UPDATE monitors SET is_active=? WHERE id=?", (int(active), monitor_id))

    def delete_monitor(self, monitor_id: int) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM monitors WHERE id=?", (monitor_id,))

    def update_monitor_status(self, monitor_id: int, status: str, error: str | None = None,
                              baseline_done: bool | None = None) -> None:
        with self.tx() as c:
            c.execute("UPDATE monitors SET last_check_at=?, last_status=?, last_error=? WHERE id=?",
                      (now(), status, error, monitor_id))
            if baseline_done is not None:
                c.execute("UPDATE monitors SET baseline_done=? WHERE id=?", (int(baseline_done), monitor_id))

    # --- проверки ---
    def start_check(self, monitor_id: int) -> int:
        with self.tx() as c:
            cur = c.execute("INSERT INTO checks(monitor_id, started_at, status) VALUES (?,?,?)",
                            (monitor_id, now(), "running"))
            return int(cur.lastrowid)

    def finish_check(self, check_id: int, status: str, received: int = 0, matched: int = 0,
                     new_count: int = 0, error: str | None = None) -> None:
        with self.tx() as c:
            c.execute("UPDATE checks SET finished_at=?, status=?, received=?, matched=?, new_count=?, error=? "
                      "WHERE id=?", (now(), status, received, matched, new_count, error, check_id))

    def list_checks(self, monitor_id: int, limit: int = 20) -> list[dict[str, Any]]:
        rows = self._conn.execute("SELECT * FROM checks WHERE monitor_id=? ORDER BY id DESC LIMIT ?",
                                  (monitor_id, limit)).fetchall()
        return [dict(r) for r in rows]

    # --- обнаруженные объявления ---
    def known_ids(self, monitor_id: int) -> set[str]:
        rows = self._conn.execute("SELECT offer_id FROM detected_offers WHERE monitor_id=?", (monitor_id,))
        return {r[0] for r in rows}

    def all_known_ids(self) -> set[str]:
        return {r[0] for r in self._conn.execute("SELECT DISTINCT offer_id FROM detected_offers")}

    def add_detected(self, monitor_id: int, offers: list[dict[str, Any]], check_id: int, is_new: bool) -> int:
        """Добавляет объявления. Уже известные ID игнорируются (INSERT OR IGNORE)."""
        added = 0
        ts = now()
        with self.tx() as c:
            for o in offers:
                cur = c.execute(
                    "INSERT OR IGNORE INTO detected_offers(monitor_id, offer_id, detected_at, published_at, "
                    "check_id, is_new, data_json) VALUES (?,?,?,?,?,?,?)",
                    (monitor_id, o["id"], ts, o.get("published_at"), check_id, int(is_new),
                     json.dumps(o, ensure_ascii=False)))
                added += cur.rowcount
        return added

    def _offers(self, where: str, params: tuple) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT d.*, m.name AS monitor_name FROM detected_offers d JOIN monitors m ON m.id=d.monitor_id "
            f"WHERE {where} ORDER BY d.detected_at DESC, d.offer_id", params).fetchall()
        out = []
        for r in rows:
            o = json.loads(r["data_json"])
            o.update(detected_at=r["detected_at"], monitor_id=r["monitor_id"], monitor_name=r["monitor_name"],
                     is_viewed=bool(r["is_viewed"]), is_new=bool(r["is_new"]), check_id=r["check_id"])
            out.append(o)
        return out

    def new_offers(self, monitor_id: int | None = None, include_viewed: bool = True) -> list[dict[str, Any]]:
        where = "d.is_new=1 AND d.is_dismissed=0"
        params: tuple = ()
        if not include_viewed:
            where += " AND d.is_viewed=0"
        if monitor_id is not None:
            where += " AND d.monitor_id=?"
            params = (monitor_id,)
        return self._offers(where, params)

    def history(self, monitor_id: int | None = None) -> list[dict[str, Any]]:
        if monitor_id is None:
            return self._offers("1=1", ())
        return self._offers("d.monitor_id=?", (monitor_id,))

    def mark_viewed(self, monitor_id: int, offer_id: str, viewed: bool = True) -> None:
        with self.tx() as c:
            c.execute("UPDATE detected_offers SET is_viewed=? WHERE monitor_id=? AND offer_id=?",
                      (int(viewed), monitor_id, offer_id))

    def mark_all_viewed(self) -> None:
        with self.tx() as c:
            c.execute("UPDATE detected_offers SET is_viewed=1 WHERE is_new=1")

    def dismiss(self, monitor_id: int, offer_id: str) -> None:
        """Убирает из «Новых», но ID остаётся в истории — повторно новым не станет."""
        with self.tx() as c:
            c.execute("UPDATE detected_offers SET is_dismissed=1 WHERE monitor_id=? AND offer_id=?",
                      (monitor_id, offer_id))
