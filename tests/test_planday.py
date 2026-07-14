from datetime import date, datetime, timezone

import pytest

from cafecaster.planday import parse_duration_hours
from cafecaster.operations import _planday_sync_window
from cafecaster.storage import Warehouse


def test_parse_planday_duration() -> None:
    assert parse_duration_hours("0:07:30") == 7.5
    assert parse_duration_hours("1:02:15") == 26.25
    assert parse_duration_hours("1.02:30:00") == 26.5


def test_planday_first_sync_backfills_then_switches_to_rolling_window(
    tmp_path,
) -> None:
    first_sale = date(2023, 2, 2)
    today = date(2026, 7, 14)
    with Warehouse(tmp_path / "planday-window.duckdb") as warehouse:
        start, end, backfill = _planday_sync_window(
            warehouse, first_sale=first_sale, current_date=today
        )
        assert (start, end, backfill) == (
            first_sale, date(2026, 8, 11), True
        )

        warehouse.set_synced_through(
            "planday", datetime(2026, 8, 11, tzinfo=timezone.utc)
        )
        start, end, backfill = _planday_sync_window(
            warehouse, first_sale=first_sale, current_date=today
        )
        assert (start, end, backfill) == (
            date(2026, 6, 16), date(2026, 8, 11), False
        )


def test_staffing_view_splits_shift_and_calculates_800_target(tmp_path) -> None:
    with Warehouse(tmp_path / "planday.duckdb") as warehouse:
        warehouse.upsert_sales([{
            "id": 1,
            "chk": 10,
            "unix_timestamp": datetime(2026, 7, 2, 7, tzinfo=timezone.utc).timestamp(),
            "product_id": 100,
            "product": "Coffee",
            "product_group_id": 1,
            "product_group": "Coffee",
            "amount": "1,000",
            "price": "1200,00",
            "discount": "0,00",
        }])
        warehouse.replace_planday_range(
            date(2026, 7, 2), date(2026, 7, 2), 10, 20,
            [{
                "id": 1000, "departmentId": 10, "employeeId": 30,
                "employeeGroupId": 20, "status": "Assigned", "date": "2026-07-02",
                "startDateTime": "2026-07-02T09:00:00",
                "endDateTime": "2026-07-02T11:00:00",
            }],
            [{
                "shiftId": 1000, "duration": "0:02:00", "cost": 200,
                "employeeId": 30, "date": "2026-07-02",
            }],
        )
        row = warehouse.connection.execute("""
            SELECT daypart, planned_staff_hours, planned_labor_cost, actual_revenue,
                   target_revenue, actual_revenue_per_staff_hour,
                   actual_labor_cost_percent, actual_staffing_status
            FROM staffing_sales_dayparts
            WHERE staffing_date = '2026-07-02' AND daypart = 'morning'
        """).fetchone()

    assert row[0] == "morning"
    assert row[1:6] == pytest.approx((2, 200, 1200, 1600, 600))
    assert row[6] == pytest.approx(100 / 6)
    assert row[7] == "labor_share_high"


def test_staffing_allocation_scales_for_break_adjusted_duration(tmp_path) -> None:
    with Warehouse(tmp_path / "planday-breaks.duckdb") as warehouse:
        warehouse.replace_planday_range(
            date(2026, 7, 2), date(2026, 7, 2), 10, 20,
            [{
                "id": 1000, "departmentId": 10, "employeeId": 30,
                "employeeGroupId": 20, "status": "Assigned", "date": "2026-07-02",
                "startDateTime": "2026-07-02T10:00:00",
                "endDateTime": "2026-07-02T14:00:00",
            }],
            [{
                "shiftId": 1000, "duration": "0:03:30", "cost": 350,
                "employeeId": 30, "date": "2026-07-02",
            }],
        )
        rows = warehouse.connection.execute("""
            SELECT daypart, planned_staff_hours
            FROM planday_shift_dayparts ORDER BY sort_order
        """).fetchall()

    assert rows[0][0] == "morning"
    assert rows[0][1] == pytest.approx(0.875)
    assert rows[1][1] == pytest.approx(2.1875)
    assert rows[2][1] == pytest.approx(0.4375)
