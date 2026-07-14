from datetime import date, timedelta
import json

import duckdb

from cafecaster.production_forecast import (
    HORIZON_DAYS,
    MODEL_EVALUATION,
    TFT_PARAMETERS,
    XGB_PARAMETERS,
    _vacation,
    load_cached_forecast,
    load_future_demand,
    write_forecast,
)


def test_production_profiles_use_selected_tuning_parameters() -> None:
    assert HORIZON_DAYS == 15
    assert XGB_PARAMETERS["n_estimators"] == 1800
    assert XGB_PARAMETERS["reg_lambda"] == 100.0
    assert TFT_PARAMETERS["input_size"] == 168
    assert TFT_PARAMETERS["max_steps"] == 500
    assert MODEL_EVALUATION["xgb"]["label"] == "Hovedforecast-XGB"
    assert MODEL_EVALUATION["summer_xgb"]["label"] == "Sommer-XGB"
    assert MODEL_EVALUATION["tft"]["label"] == "TFT-alternativ"


def test_vacation_feature_covers_summer_and_autumn() -> None:
    assert _vacation(date(2026, 7, 13))
    assert _vacation(date(2026, 10, 12))
    assert not _vacation(date(2026, 9, 14))


def test_forecast_cache_requires_matching_signature(tmp_path) -> None:
    path = tmp_path / "forecast.json"
    write_forecast(path, {"signature": "current", "days": []})
    assert load_cached_forecast(path, "current") == {
        "signature": "current", "days": []
    }
    assert load_cached_forecast(path, "stale") is None
    assert json.loads(path.read_text(encoding="utf-8"))["signature"] == "current"


def test_future_demand_completes_horizon_when_weather_has_only_14_days() -> None:
    connection = duckdb.connect()
    connection.execute("CREATE TABLE training_day_quality (sale_date DATE)")
    connection.execute("INSERT INTO training_day_quality VALUES (DATE '2026-07-12')")
    connection.execute("""
        CREATE TABLE features_forecast_daily (
            weather_date DATE, temperature_mean DOUBLE, temperature_max DOUBLE,
            precipitation_sum DOUBLE, sunshine_hours DOUBLE,
            rainy_hours DOUBLE, wind_speed_mean DOUBLE
        )
    """)
    connection.execute("""
        CREATE TABLE calendar_daily (
            event_date DATE, is_public_holiday BOOLEAN,
            is_observance BOOLEAN, is_day_off BOOLEAN,
            is_school_holiday BOOLEAN
        )
    """)
    start = date(2026, 7, 14)
    connection.executemany(
        "INSERT INTO features_forecast_daily VALUES (?, 20, 25, 0, 10, 0, 5)",
        [(start + timedelta(days=offset),) for offset in range(14)],
    )
    connection.execute("""
        INSERT INTO calendar_daily
        VALUES (DATE '2026-07-28', TRUE, FALSE, TRUE, FALSE)
    """)

    future = load_future_demand(connection)

    assert len(future) == 15
    assert future[-1].demand_date == date(2026, 7, 28)
    assert future[-1].temperature_max is None
    assert future[-1].is_public_holiday
