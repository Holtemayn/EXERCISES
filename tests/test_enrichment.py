from datetime import date, datetime, timezone

from cafecaster.enrichment import parse_hourly, sync_calendar, weather_type
from cafecaster.storage import Warehouse


def hourly_payload(day: str = "2026-07-01") -> dict:
    times = [f"{day}T{hour:02d}:00" for hour in range(24)]
    return {"hourly": {
        "time": times,
        "temperature_2m": list(range(24)),
        "apparent_temperature": list(range(24)),
        "relative_humidity_2m": [60] * 24,
        "precipitation": [1 if hour == 11 else 0 for hour in range(24)],
        "rain": [1 if hour == 11 else 0 for hour in range(24)],
        "showers": [0] * 24,
        "snowfall": [0] * 24,
        "weather_code": [95 if hour == 11 else 1 for hour in range(24)],
        "cloud_cover": [50] * 24,
        "cloud_cover_low": [20] * 24,
        "cloud_cover_mid": [20] * 24,
        "cloud_cover_high": [10] * 24,
        "sunshine_duration": [1800] * 24,
        "shortwave_radiation": [200] * 24,
        "wind_speed_10m": [10] * 24,
        "wind_direction_10m": [180] * 24,
        "wind_gusts_10m": [20] * 24,
    }}


def test_parse_hourly_keeps_only_08_through_21() -> None:
    rows = parse_hourly(hourly_payload(), source="test")
    assert [row["weather_hour"] for row in rows] == list(range(8, 22))
    thunder = next(row for row in rows if row["weather_hour"] == 11)
    assert thunder["is_thunder"] is True
    assert thunder["weather_type"] == "thunderstorm"
    assert weather_type(0) == "clear"


class FakeCalendar:
    def events(self, year: int):
        return [{
            "name": "Testdag", "slug": "testdag", "date": f"{year}-07-01",
            "isHoliday": True, "isOptional": False, "isDayOff": True,
            "urls": {"year": "https://example.test/testdag"},
        }]


def test_training_views_join_calendar_and_row_level_weather(tmp_path) -> None:
    with Warehouse(tmp_path / "enrichment.duckdb") as warehouse:
        warehouse.upsert_sales([{
            "id": 1,
            "chk": 10,
            "unix_timestamp": datetime(2026, 7, 1, 9, tzinfo=timezone.utc).timestamp(),
            "product_id": 100,
            "product": "Coffee",
            "product_group_id": 1,
            "product_group": "Coffee",
            "amount": "1,000",
            "price": "40,00",
            "discount": "0,00",
        }])
        sync_calendar(FakeCalendar(), warehouse, 2026, 2026)
        warehouse.upsert_observed_weather(parse_hourly(hourly_payload(), source="test"))

        line = warehouse.connection.execute("""
            SELECT sale_hour, sales_daypart, is_public_holiday, temperature_2m, has_weather
            FROM features_training_sale_lines
        """).fetchone()
        daily = warehouse.connection.execute("""
            SELECT opening_weather_hours, precipitation_sum, sunshine_hours, has_thunder
            FROM features_training_daily
        """).fetchone()

    assert line == (11, "lunch", True, 11, True)
    assert daily == (14, 1, 7, True)


def test_sync_calendar_expands_copenhagen_2022_school_holidays(tmp_path) -> None:
    with Warehouse(tmp_path / "school-holidays.duckdb") as warehouse:
        sync_calendar(FakeCalendar(), warehouse, 2022, 2022)
        periods = warehouse.connection.execute("""
            SELECT MIN(event_date), MAX(event_date), COUNT(DISTINCT event_date)
            FROM calendar_events
            WHERE is_school_holiday
        """).fetchone()
        summer = warehouse.connection.execute("""
            SELECT COUNT(*)
            FROM calendar_daily
            WHERE event_date BETWEEN DATE '2022-06-27' AND DATE '2022-08-05'
              AND is_school_holiday
        """).fetchone()[0]

    assert periods == (date(2022, 2, 14), date(2022, 12, 31), 70)
    assert summer == 40


def test_training_cleaning_pairs_reversals_and_excludes_noise(tmp_path) -> None:
    base = datetime(2026, 7, 2, 8, tzinfo=timezone.utc)  # 10:00 Copenhagen
    sales = [
        (1, 10, base, 100, "Coffee", "100,00"),
        (2, 11, base.replace(minute=5), 100, "Coffee", "-100,00"),
        (3, 12, base.replace(hour=9), 101, "Tea", "200,00"),
        (4, 13, base.replace(hour=10), 102, "Catering", "6000,00"),
        (5, 14, base.replace(hour=21), 103, "Late", "300,00"),  # 23:00 local
    ]
    with Warehouse(tmp_path / "clean.duckdb") as warehouse:
        warehouse.connection.execute(
            "UPDATE training_rules SET min_daily_net_sales = 100 WHERE rule_set_id = 'default'"
        )
        warehouse.upsert_sales([{
            "id": sale_id, "chk": check, "unix_timestamp": sold_at.timestamp(),
            "product_id": product_id, "product": product, "product_group_id": 1,
            "product_group": "Test", "amount": "1,000", "price": price,
            "discount": "0,00",
        } for sale_id, check, sold_at, product_id, product, price in sales])
        counts = warehouse.connection.execute("""
            SELECT
                COUNT(*) FILTER (WHERE is_reversal_pair),
                COUNT(*) FILTER (WHERE is_large_check),
                COUNT(*) FILTER (WHERE NOT is_within_opening_hours),
                COUNT(*) FILTER (WHERE is_transaction_eligible)
            FROM training_line_disposition
        """).fetchone()
        quality = warehouse.connection.execute("""
            SELECT cleaned_net_sales, is_low_day, is_baseline_eligible
            FROM training_day_quality
        """).fetchone()
        warehouse.upsert_business_event(
            date(2026, 7, 2), "test-event", "Test Event", "business_event"
        )
        event_quality = warehouse.connection.execute("""
            SELECT is_event_day, is_baseline_eligible FROM training_day_quality
        """).fetchone()

    assert counts == (2, 1, 1, 1)
    assert quality == (200, False, True)
    assert event_quality == (True, False)


def test_training_cleaning_excludes_all_staff_products(tmp_path) -> None:
    base = datetime(2026, 7, 3, 10, tzinfo=timezone.utc)
    with Warehouse(tmp_path / "staff.duckdb") as warehouse:
        warehouse.upsert_sales([{
            "id": 1, "chk": 10, "unix_timestamp": base.timestamp(),
            "product_id": 100, "product": "Staff-drink", "product_group_id": 1,
            "product_group": "Diverse", "amount": "1,000", "price": "-45,00",
            "discount": "45,00",
        }, {
            "id": 2, "chk": 11, "unix_timestamp": base.timestamp(),
            "product_id": 101, "product": "STAFF meal", "product_group_id": 1,
            "product_group": "Diverse", "amount": "1,000", "price": "0,00",
            "discount": "0,00",
        }, {
            "id": 3, "chk": 12, "unix_timestamp": base.timestamp(),
            "product_id": 102, "product": "Coffee", "product_group_id": 2,
            "product_group": "Coffee", "amount": "1,000", "price": "40,00",
            "discount": "0,00",
        }])
        rows = warehouse.connection.execute("""
            SELECT product_name, is_staff_product, is_unmatched_negative,
                   is_transaction_eligible, transaction_exclusion_reasons
            FROM training_line_disposition ORDER BY sale_line_id
        """).fetchall()

    assert rows == [
        ("Staff-drink", True, False, False, "staff_product"),
        ("STAFF meal", True, False, False, "staff_product"),
        ("Coffee", False, False, True, ""),
    ]
