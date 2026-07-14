from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from cafecaster.storage import Warehouse
from cafecaster.sync import backfill_sales


TZ = ZoneInfo("Europe/Copenhagen")


class FakeClient:
    def __init__(self) -> None:
        self.calls = 0

    def export_sales(self, start, end):
        self.calls += 1
        return [{
            "id": int(start.timestamp()), "chk": 1, "unix_timestamp": int(start.timestamp()),
            "amount": 1, "price": "10,00", "discount": "0,00",
        }]


def test_backfill_resumes_completed_days(tmp_path: Path) -> None:
    start = datetime(2026, 7, 1, tzinfo=TZ)
    end = datetime(2026, 7, 3, tzinfo=TZ)
    client = FakeClient()
    with Warehouse(tmp_path / "test.duckdb") as warehouse:
        first = backfill_sales(client, warehouse, start, end, delay=0, progress=lambda _: None)
        second = backfill_sales(client, warehouse, start, end, delay=0, progress=lambda _: None)
        count = warehouse.connection.execute("SELECT count(*) FROM sales").fetchone()[0]
    assert first.days_completed == 2
    assert second.days_skipped == 2
    assert client.calls == 2
    assert count == 2


def test_backfill_batches_and_checkpoints_each_day(tmp_path: Path) -> None:
    start = datetime(2026, 7, 1, tzinfo=TZ)
    end = datetime(2026, 7, 3, tzinfo=TZ)
    client = FakeClient()
    with Warehouse(tmp_path / "batch.duckdb") as warehouse:
        result = backfill_sales(
            client, warehouse, start, end, batch_days=3, delay=0, progress=lambda _: None
        )
        days = warehouse.completed_days("sales", start.date(), end.date())
    assert result.days_completed == 2
    assert client.calls == 1
    assert days == {start.date(), datetime(2026, 7, 2).date()}
