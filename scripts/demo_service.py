from __future__ import annotations

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dashboard" / "dist"
FORBIDDEN_RUNTIME_VARIABLES = (
    "ONLINEPOS_FIRMA_ID", "ONLINEPOS_TOKEN", "PLANDAY_CLIENT_ID",
    "PLANDAY_REFRESH_TOKEN", "PLANDAY_DEPARTMENT_ID",
    "PLANDAY_EMPLOYEE_GROUP_ID", "PLANDAY_REVENUE_UNIT_ID", "DATABASE_URL",
)


def validate_demo_runtime() -> None:
    if os.getenv("DEMO_MODE", "").strip().lower() != "true":
        raise RuntimeError("Demo-servicen kræver DEMO_MODE=true")
    present = [name for name in FORBIDDEN_RUNTIME_VARIABLES if os.getenv(name)]
    if present:
        raise RuntimeError(
            "Demo-servicen afviser produktions-/integrationsvariable: " + ", ".join(present)
        )
    if not (DIST / "index.html").is_file():
        raise FileNotFoundError("Det statiske demo-build mangler")


class DemoHandler(SimpleHTTPRequestHandler):
    def end_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; img-src 'self' data:; "
            "connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'",
        )
        super().end_headers()

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path == "/healthz":
            body = json.dumps({"status": "ready", "mode": "synthetic-demo"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        candidate = DIST / path.lstrip("/")
        if path != "/" and not candidate.suffix and candidate.with_suffix(".html").is_file():
            self.path = f"{path}.html"
        super().do_GET()


def main() -> None:
    validate_demo_runtime()
    server = ThreadingHTTPServer(
        ("0.0.0.0", int(os.getenv("PORT", "3000"))),
        partial(DemoHandler, directory=str(DIST)),
    )
    print(f"CafeCaster syntetisk demo på port {server.server_port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
