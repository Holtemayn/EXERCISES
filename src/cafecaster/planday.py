from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
import json
import time
from typing import Any, Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from .storage import Warehouse


class PlandayAPIError(RuntimeError):
    pass


def parse_duration_hours(value: str | None) -> float | None:
    """Parse Planday TimeAndCost durations such as ``0:07:30`` (d:h:m)."""
    if not value:
        return None
    text = value.strip()
    if "." in text:
        days_text, clock = text.split(".", 1)
        parts = [int(part) for part in clock.split(":")]
        if len(parts) != 3:
            raise ValueError(f"Unsupported Planday duration: {value}")
        hours, minutes, seconds = parts
        return int(days_text) * 24 + hours + minutes / 60 + seconds / 3600
    parts = [int(part) for part in text.split(":")]
    if len(parts) == 3:
        days, hours, minutes = parts
        return days * 24 + hours + minutes / 60
    if len(parts) == 4:
        days, hours, minutes, seconds = parts
        return days * 24 + hours + minutes / 60 + seconds / 3600
    raise ValueError(f"Unsupported Planday duration: {value}")


def parse_local_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.replace(tzinfo=None) if parsed.tzinfo is None else parsed.astimezone(
        ZoneInfo("Europe/Copenhagen")
    ).replace(tzinfo=None)


class PlandayClient:
    def __init__(
        self,
        client_id: str,
        refresh_token: str,
        *,
        api_base_url: str = "https://openapi.planday.com",
        token_url: str = "https://id.planday.com/connect/token",
        timeout: float = 45,
        retries: int = 2,
    ) -> None:
        self.client_id = client_id
        self.refresh_token = refresh_token
        self.api_base_url = api_base_url.rstrip("/")
        self.token_url = token_url
        self.timeout = timeout
        self.retries = retries
        self._access_token: str | None = None
        self._access_token_expires_at = 0.0

    def _token(self) -> str:
        if self._access_token and time.time() < self._access_token_expires_at - 60:
            return self._access_token
        body = urlencode({
            "client_id": self.client_id,
            "grant_type": "refresh_token",
            "refresh_token": self.refresh_token,
        }).encode()
        request = Request(
            self.token_url,
            data=body,
            method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        )
        payload = self._request(request)
        token = payload.get("access_token") if isinstance(payload, dict) else None
        if not token:
            raise PlandayAPIError("Planday token response did not contain access_token")
        self._access_token = str(token)
        self._access_token_expires_at = time.time() + int(payload.get("expires_in") or 3600)
        return self._access_token

    def _request(self, request: Request) -> Any:
        for attempt in range(self.retries + 1):
            try:
                with urlopen(request, timeout=self.timeout) as response:
                    return json.loads(response.read().decode("utf-8"))
            except HTTPError as exc:
                if exc.code < 500 or attempt == self.retries:
                    raise PlandayAPIError(f"Planday returned HTTP {exc.code}") from exc
            except (URLError, TimeoutError, json.JSONDecodeError) as exc:
                if attempt == self.retries:
                    raise PlandayAPIError(f"Planday request failed: {exc}") from exc
            time.sleep(0.5 * (2**attempt))
        raise AssertionError("unreachable")

    def get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        query = urlencode(params, doseq=True)
        request = Request(
            f"{self.api_base_url}{path}?{query}",
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {self._token()}",
                "X-ClientId": self.client_id,
                "User-Agent": "CafeCaster/0.1",
            },
        )
        payload = self._request(request)
        if not isinstance(payload, dict):
            raise PlandayAPIError("Planday returned an invalid JSON payload")
        return payload

    def shifts(
        self, start: date, end: date, department_id: int, employee_group_id: int
    ) -> list[dict[str, Any]]:
        offset = 0
        rows: list[dict[str, Any]] = []
        while True:
            payload = self.get("/scheduling/v1.0/shifts", {
                "DepartmentId": department_id,
                "EmployeeGroupId": employee_group_id,
                "From": start.isoformat(),
                "To": end.isoformat(),
                "Limit": 5000,
                "Offset": offset,
            })
            page = payload.get("data") or []
            if not isinstance(page, list):
                raise PlandayAPIError("Planday shifts payload did not contain a data list")
            rows.extend(row for row in page if isinstance(row, dict))
            paging = payload.get("paging") or {}
            total = int(paging.get("total") or len(rows))
            if not page or len(rows) >= total:
                return rows
            offset += len(page)

    def time_and_cost(self, start: date, end: date, department_id: int) -> list[dict[str, Any]]:
        payload = self.get(f"/scheduling/v1.0/timeandcost/{department_id}", {
            "from": start.isoformat(), "to": end.isoformat()
        })
        data = payload.get("data") or {}
        costs = data.get("costs") or [] if isinstance(data, dict) else []
        if not isinstance(costs, list):
            raise PlandayAPIError("Planday TimeAndCost payload did not contain costs")
        return [row for row in costs if isinstance(row, dict)]


@dataclass(frozen=True)
class PlandaySyncResult:
    shifts: int
    shift_costs: int


def _month_chunks(start: date, end: date) -> Iterable[tuple[date, date]]:
    cursor = start
    while cursor <= end:
        next_month = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)
        chunk_end = min(end, next_month - timedelta(days=1))
        yield cursor, chunk_end
        cursor = chunk_end + timedelta(days=1)


def sync_planday(
    client: PlandayClient,
    warehouse: Warehouse,
    start: date,
    end: date,
    department_id: int,
    employee_group_id: int,
) -> PlandaySyncResult:
    shift_count = 0
    cost_count = 0
    for chunk_start, chunk_end in _month_chunks(start, end):
        shifts = client.shifts(chunk_start, chunk_end, department_id, employee_group_id)
        shift_ids = {int(row["id"]) for row in shifts if row.get("id") is not None}
        costs = [
            row for row in client.time_and_cost(chunk_start, chunk_end, department_id)
            if row.get("shiftId") is not None and int(row["shiftId"]) in shift_ids
        ]
        warehouse.replace_planday_range(
            chunk_start, chunk_end, department_id, employee_group_id, shifts, costs
        )
        shift_count += len(shifts)
        cost_count += len({int(row["shiftId"]) for row in costs})
    return PlandaySyncResult(shift_count, cost_count)
