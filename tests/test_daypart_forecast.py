from datetime import date, timedelta

import numpy as np
import duckdb

from cafecaster.daypart_forecast import (
    DAYPARTS,
    DaypartDemand,
    DaypartFeatureBuilder,
    load_future_dayparts,
)


def test_daypart_features_use_only_history_before_origin() -> None:
    start = date(2026, 1, 5)
    rows = []
    for week in range(10):
        current = start + timedelta(days=week * 7)
        rows.extend(
            DaypartDemand(current, part, 0.1 + index * 0.1)
            for index, part in enumerate(DAYPARTS)
        )
    builder = DaypartFeatureBuilder(start).fit(rows)
    target = DaypartDemand(start + timedelta(days=70), "lunch", None)
    values = builder.row(target, target.demand_date)
    assert len(values) == 26
    assert np.isclose(values[-2], 0.2)
    assert np.isclose(values[-1], 0.2)


def test_daypart_shares_are_a_complete_partition() -> None:
    assert DAYPARTS == ("morning", "lunch", "afternoon", "evening")


def test_future_dayparts_include_dates_without_weather() -> None:
    connection = duckdb.connect()
    connection.execute("""
        CREATE TABLE features_forecast_dayparts (
            weather_date DATE, daypart VARCHAR,
            temperature_mean DOUBLE, precipitation_sum DOUBLE,
            sunshine_hours DOUBLE, wind_speed_mean DOUBLE
        )
    """)
    connection.execute("""
        CREATE TABLE calendar_daily (
            event_date DATE, is_public_holiday BOOLEAN, is_observance BOOLEAN
        )
    """)
    first = date(2026, 7, 28)
    second = first + timedelta(days=1)
    connection.executemany(
        "INSERT INTO features_forecast_dayparts VALUES (?, ?, 20, 0, 3, 5)",
        [(first, part) for part in DAYPARTS],
    )
    connection.execute(
        "INSERT INTO calendar_daily VALUES (?, TRUE, FALSE)", [second]
    )

    rows = load_future_dayparts(connection, [first, second])

    assert len(rows) == 8
    missing_weather = [row for row in rows if row.demand_date == second]
    assert [row.daypart for row in missing_weather] == list(DAYPARTS)
    assert all(row.temperature_mean is None for row in missing_weather)
    assert all(row.is_public_holiday for row in missing_weather)
