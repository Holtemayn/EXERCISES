from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import time
from typing import Callable
from zoneinfo import ZoneInfo

from .client import OnlinePOSClient
from .storage import Warehouse


COPENHAGEN = ZoneInfo("Europe/Copenhagen")


def sync_products(client: OnlinePOSClient, warehouse: Warehouse) -> int:
    return warehouse.upsert_products(client.get_products())


def sync_sales(
    client: OnlinePOSClient,
    warehouse: Warehouse,
    start: datetime,
    end: datetime,
) -> int:
    total = 0
    cursor = start
    while cursor < end:
        chunk_end = min(cursor + timedelta(days=1), end)
        total += warehouse.upsert_sales(client.export_sales(cursor, chunk_end))
        warehouse.set_synced_through("sales", chunk_end)
        cursor = chunk_end
    return total


@dataclass(frozen=True)
class BackfillResult:
    days_completed: int
    days_skipped: int
    days_failed: int
    rows_received: int


def backfill_sales(
    client: OnlinePOSClient,
    warehouse: Warehouse,
    start: datetime,
    end: datetime,
    *,
    delay: float = 0.25,
    batch_days: int = 1,
    progress: Callable[[str], None] = print,
) -> BackfillResult:
    completed = warehouse.completed_days("sales", start.date(), end.date())
    cursor = start
    days_completed = days_skipped = days_failed = rows_received = 0

    while cursor < end:
        day = cursor.date()
        if day in completed:
            days_skipped += 1
            progress(f"{day}: already complete, skipped")
            cursor = min(cursor + timedelta(days=1), end)
            continue
        chunk_end = cursor
        for _ in range(max(1, batch_days)):
            candidate = min(chunk_end + timedelta(days=1), end)
            if candidate == chunk_end:
                break
            chunk_end = candidate
            if chunk_end < end and chunk_end.date() in completed:
                break
        try:
            rows = client.export_sales(cursor, chunk_end)
            warehouse.upsert_sales(rows)
            counts = {}
            for row in rows:
                sold_day = datetime.fromtimestamp(row["unix_timestamp"], COPENHAGEN).date()
                counts[sold_day] = counts.get(sold_day, 0) + 1
            marker = cursor
            while marker < chunk_end:
                marker_day = marker.date()
                count = counts.get(marker_day, 0)
                warehouse.mark_day_complete("sales", marker_day, count)
                warning = " WARNING: possible API limit" if count in (1000, 10000) else ""
                progress(f"{marker_day}: {count} lines stored{warning}")
                days_completed += 1
                marker += timedelta(days=1)
            warehouse.set_synced_through("sales", chunk_end)
            rows_received += len(rows)
        except Exception as exc:
            marker = cursor
            while marker < chunk_end:
                warehouse.record_failure("sales", marker.date(), str(exc))
                days_failed += 1
                progress(f"{marker.date()}: FAILED ({exc})")
                marker += timedelta(days=1)
        cursor = chunk_end
        if cursor < end and delay:
            time.sleep(delay)

    return BackfillResult(days_completed, days_skipped, days_failed, rows_received)
