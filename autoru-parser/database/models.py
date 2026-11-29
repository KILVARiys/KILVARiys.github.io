"""Схема SQLite и простые модели."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from services.filters import SearchFilters

SCHEMA = """
CREATE TABLE IF NOT EXISTS monitors (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    name             TEXT NOT NULL,
    filters_json     TEXT NOT NULL,
    interval_minutes INTEGER NOT NULL,
    is_active        INTEGER NOT NULL DEFAULT 1,
    baseline_done    INTEGER NOT NULL DEFAULT 0,
    notify_first     INTEGER NOT NULL DEFAULT 0,
    created_at       TEXT NOT NULL,
    last_check_at    TEXT,
    last_status      TEXT,
    last_error       TEXT
);

-- Каждое объявление попадает в мониторинг один раз: (monitor_id, offer_id) уникальны
CREATE TABLE IF NOT EXISTS detected_offers (
    monitor_id    INTEGER NOT NULL REFERENCES monitors(id) ON DELETE CASCADE,
    offer_id      TEXT NOT NULL,
    detected_at   TEXT NOT NULL,
    published_at  TEXT,
    check_id      INTEGER,
    is_new        INTEGER NOT NULL DEFAULT 1,   -- 0 — найдено при первой (базовой) проверке
    is_viewed     INTEGER NOT NULL DEFAULT 0,
    is_dismissed  INTEGER NOT NULL DEFAULT 0,
    data_json     TEXT NOT NULL,
    PRIMARY KEY (monitor_id, offer_id)
);

CREATE TABLE IF NOT EXISTS checks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    monitor_id  INTEGER NOT NULL REFERENCES monitors(id) ON DELETE CASCADE,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    status      TEXT NOT NULL,
    received    INTEGER DEFAULT 0,
    matched     INTEGER DEFAULT 0,
    new_count   INTEGER DEFAULT 0,
    error       TEXT
);

CREATE INDEX IF NOT EXISTS idx_detected_new ON detected_offers(is_new, is_dismissed);
"""


@dataclass
class Monitor:
    id: int
    name: str
    filters: SearchFilters
    interval_minutes: int
    is_active: bool
    baseline_done: bool
    notify_first: bool
    created_at: str
    last_check_at: str | None
    last_status: str | None
    last_error: str | None

    @classmethod
    def from_row(cls, row: Any) -> "Monitor":
        return cls(
            id=row["id"], name=row["name"],
            filters=SearchFilters.from_dict(json.loads(row["filters_json"])),
            interval_minutes=row["interval_minutes"], is_active=bool(row["is_active"]),
            baseline_done=bool(row["baseline_done"]), notify_first=bool(row["notify_first"]),
            created_at=row["created_at"], last_check_at=row["last_check_at"],
            last_status=row["last_status"], last_error=row["last_error"],
        )
