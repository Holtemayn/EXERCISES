from __future__ import annotations

from datetime import datetime
import json
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class OnlinePOSError(RuntimeError):
    pass


class OnlinePOSClient:
    def __init__(
        self,
        base_url: str,
        firma_id: str,
        token: str,
        *,
        timeout: float = 30,
        retries: int = 2,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.retries = retries
        self.headers = {
            "Accept": "application/json",
            "firmaid": firma_id,
            "token": token,
            "User-Agent": "CafeCaster/0.1",
        }

    def get_products(self) -> list[dict[str, Any]]:
        payload = self._request("GET", "/getProducts")
        products = payload.get("products", []) if isinstance(payload, dict) else []
        if not isinstance(products, list):
            raise OnlinePOSError("OnlinePOS returned an invalid products payload")
        return products

    def export_sales(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        if start.tzinfo is None or end.tzinfo is None:
            raise ValueError("start and end must be timezone-aware")
        if start >= end:
            raise ValueError("start must be before end")
        payload = self._request(
            "POST",
            "/exportSales",
            {"from": int(start.timestamp()), "to": int(end.timestamp())},
        )
        wrapped = payload.get("sales", []) if isinstance(payload, dict) else []
        if not isinstance(wrapped, list):
            raise OnlinePOSError("OnlinePOS returned an invalid sales payload")
        return [item["line"] for item in wrapped if isinstance(item, dict) and isinstance(item.get("line"), dict)]

    def _request(self, method: str, path: str, form: dict[str, Any] | None = None) -> Any:
        data = urlencode(form).encode() if form is not None else None
        headers = dict(self.headers)
        if data is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        request = Request(f"{self.base_url}{path}", data=data, headers=headers, method=method)

        for attempt in range(self.retries + 1):
            try:
                with urlopen(request, timeout=self.timeout) as response:
                    return json.loads(response.read().decode("utf-8"))
            except HTTPError as exc:
                if exc.code < 500 or attempt == self.retries:
                    raise OnlinePOSError(f"OnlinePOS returned HTTP {exc.code}") from exc
            except (URLError, TimeoutError, json.JSONDecodeError) as exc:
                if attempt == self.retries:
                    raise OnlinePOSError(f"OnlinePOS request failed: {exc}") from exc
            time.sleep(0.5 * (2**attempt))
        raise AssertionError("unreachable")
