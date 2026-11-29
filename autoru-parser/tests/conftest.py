"""Тестовая инфраструктура: HTTP-ответы берутся из сохранённых JSON в tests/fixtures.

В обычном режиме приложения фикстуры не используются.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FIXTURES = Path(__file__).parent / "fixtures"

from database.db import Database  # noqa: E402
from parser import source as source_mod  # noqa: E402
from parser.source import AutoruApiSource  # noqa: E402


def load(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


class FakeResponse:
    def __init__(self, status: int = 200, payload=None, headers=None, text=""):
        self.status_code = status
        self._payload = payload
        self.headers = headers or {}
        self.text = text or json.dumps(payload or {}, ensure_ascii=False)

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class FakeSession:
    """Подменяет requests.Session. routes: {(path_suffix, page|None): FakeResponse|Exception}."""

    def __init__(self):
        self.calls: list[tuple[str, dict, dict]] = []
        self.routes: dict = {}
        self.fail: list = []  # очередь ошибок, применяемых до routes

    def request(self, method, url, headers=None, timeout=None, params=None, **kw):
        self.calls.append((url, dict(params or {}), dict(headers or {})))
        if self.fail:
            err = self.fail.pop(0)
            if isinstance(err, Exception):
                raise err
            return err
        page = (params or {}).get("page")
        lookup = (params or {}).get("bc_lookup")
        for (suffix, key), resp in self.routes.items():
            if url.endswith(suffix) and key in (None, page, lookup):
                if isinstance(resp, Exception):
                    raise resp
                return resp
        return FakeResponse(404, None, text="not found")


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(source_mod.time, "sleep", lambda s: None)


@pytest.fixture
def session() -> FakeSession:
    s = FakeSession()
    s.routes = {
        ("/user/offers/cars", 1): FakeResponse(200, load("user_offers_cars_page1")),
        ("/user/offers/cars", 2): FakeResponse(200, load("user_offers_cars_page2")),
        ("/user/offers/moto", None): FakeResponse(200, load("user_offers_moto")),
        ("/search/cars/breadcrumbs", "BMW"): FakeResponse(200, load("breadcrumbs_models_bmw")),
        ("/search/cars/breadcrumbs", None): FakeResponse(200, load("breadcrumbs_marks")),
    }
    return s


@pytest.fixture
def api(session) -> AutoruApiSource:
    return AutoruApiSource(token="test-token", session_id="sess", session=session, min_interval=0, max_retries=2)


@pytest.fixture
def db(tmp_path) -> Database:
    d = Database(tmp_path / "test.db")
    yield d
    d.close()


__all__ = ["FakeResponse", "FakeSession", "load", "requests"]


def pytest_addoption(parser):
    parser.addoption("--live", action="store_true", default=False, help="запустить живой тест Selenium против auto.ru")
