from __future__ import annotations

from datetime import datetime, timedelta
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import signal
import threading
import traceback
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from cafecaster.operations import build_dashboard_from_state, run_daily_pipeline


ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dashboard" / "dist"
TIMEZONE = ZoneInfo("Europe/Copenhagen")
STOP = threading.Event()
READY = threading.Event()


class DashboardHandler(SimpleHTTPRequestHandler):
    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/healthz":
            body = json.dumps({
                "status": "ready" if READY.is_set() else "initializing"
            }).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if not (DIST / "index.html").is_file():
            body = (
                "<!doctype html><meta charset='utf-8'><title>CafeCaster</title>"
                "<h1>CafeCaster klargøres</h1>"
                "<p>Dashboardet bygges ved næste natlige datakørsel.</p>"
            ).encode()
            self.send_response(503)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        candidate = DIST / path.lstrip("/")
        if path != "/" and not candidate.suffix and (candidate.with_suffix(".html")).is_file():
            self.path = f"{path}.html"
        super().do_GET()

    def log_message(self, format: str, *args: object) -> None:
        print(f"http {self.address_string()} {format % args}", flush=True)


def next_run(now: datetime) -> datetime:
    hour = int(os.getenv("PIPELINE_HOUR", "4"))
    minute = int(os.getenv("PIPELINE_MINUTE", "15"))
    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return candidate if candidate > now else candidate + timedelta(days=1)


def scheduler() -> None:
    while not STOP.is_set():
        now = datetime.now(TIMEZONE)
        scheduled = next_run(now)
        delay = max(0.0, (scheduled - now).total_seconds())
        print(f"Næste daglige pipeline: {scheduled.isoformat()}", flush=True)
        if STOP.wait(delay):
            return
        try:
            result = run_daily_pipeline()
            print(json.dumps(result, ensure_ascii=False), flush=True)
        except Exception:
            traceback.print_exc()


def bootstrap_and_schedule() -> None:
    try:
        state = build_dashboard_from_state()
        print(json.dumps({"startup_dashboard": state}, ensure_ascii=False), flush=True)
        READY.set()
    except Exception:
        traceback.print_exc()
        if (DIST / "index.html").is_file():
            READY.set()
        print(
            "Ingen data-, POS- eller forecastkørsel ved opstart; "
            "afventer den natlige pipeline",
            flush=True,
        )
    scheduler()


def main() -> None:
    server = ThreadingHTTPServer(
        ("0.0.0.0", int(os.getenv("PORT", "3000"))),
        partial(DashboardHandler, directory=str(DIST)),
    )
    thread = threading.Thread(
        target=bootstrap_and_schedule, name="daily-pipeline", daemon=True
    )
    thread.start()

    def stop_service(*_: object) -> None:
        STOP.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop_service)
    signal.signal(signal.SIGINT, stop_service)
    print(
        f"CafeCaster server på port {server.server_port}; "
        "natlig pipeline planlægges",
        flush=True,
    )
    try:
        server.serve_forever()
    finally:
        STOP.set()
        server.server_close()
        thread.join(timeout=5)


if __name__ == "__main__":
    main()
