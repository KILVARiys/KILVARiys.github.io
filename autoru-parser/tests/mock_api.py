"""Локальный mock официального API — ТОЛЬКО для ручной проверки интерфейса.

Отдаёт сохранённые ответы из tests/fixtures. В обычном режиме не используется.

    python tests/mock_api.py 8599
    # в другом терминале:
    #   AUTORU_API_URL=http://127.0.0.1:8599/1.0 AUTORU_API_TOKEN=test streamlit run app.py
    # «появление» нового объявления:  curl http://127.0.0.1:8599/admin/add-new
"""
from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

FIX = Path(__file__).parent / "fixtures"
STATE = {"new": False, "down": False}


def load(name: str) -> dict:
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        url = urlparse(self.path)
        qs = parse_qs(url.query)
        if url.path == "/admin/add-new":
            STATE["new"] = True
            return self._send(200, {"ok": True})
        if url.path == "/admin/toggle-down":
            STATE["down"] = not STATE["down"]
            return self._send(200, STATE)
        if STATE["down"]:
            return self._send(503, {"status": "ERROR"})
        if not self.headers.get("x-authorization"):
            return self._send(401, {"error": "NO_AUTH"})
        if url.path == "/1.0/user/offers/cars":
            page = int(qs.get("page", ["1"])[0])
            data = load(f"user_offers_cars_page{min(page, 2)}")
            if page == 1 and STATE["new"]:
                data["offers"].insert(0, load("user_offers_cars_new")["offers"][0])
            return self._send(200, data)
        if url.path == "/1.0/user/offers/moto":
            return self._send(200, load("user_offers_moto"))
        if url.path == "/1.0/search/cars/breadcrumbs":
            lookup = qs.get("bc_lookup", [""])[0]
            return self._send(200, load("breadcrumbs_models_bmw" if lookup == "BMW" else "breadcrumbs_marks"))
        return self._send(404, {"error": "NOT_FOUND"})


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8599
    print(f"Mock API: http://127.0.0.1:{port}/1.0")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
