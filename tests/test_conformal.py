from datetime import date, datetime, timezone

import numpy as np

from cafecaster.conformal import (
    build_calibration,
    conformal_radius,
    load_historical_errors,
    prediction_interval,
)
from cafecaster.storage import Warehouse
from cafecaster.forecasting import DailyDemand
from cafecaster.production_forecast import build_forecast_payload


def test_95_percent_radius_requires_nineteen_completed_errors() -> None:
    assert conformal_radius(range(1, 19)) is None
    assert conformal_radius(range(1, 20)) == 19


def test_calibration_prefers_horizon_bucket_and_falls_back_to_pool() -> None:
    rows = [
        {"date": date(2026, 1, index + 1), "horizon": 1, "residual": index + 1}
        for index in range(19)
    ] + [
        {"date": date(2026, 2, index + 1), "horizon": 10, "residual": 100 + index}
        for index in range(5)
    ]

    calibration = build_calibration({"xgb": rows})

    assert calibration["xgb"]["1-3"]["source"] == "1-3"
    assert calibration["xgb"]["1-3"]["radius"] == 19
    assert calibration["xgb"]["8-15"]["source"] == "all_horizons"
    assert calibration["xgb"]["8-15"]["observations"] == 24


def test_prediction_interval_is_non_negative_and_carries_evidence() -> None:
    calibration = build_calibration({
        "xgb": [
            {"date": date(2026, 1, index + 1), "horizon": 1, "residual": index + 1}
            for index in range(19)
        ]
    })

    interval = prediction_interval(
        10, model="xgb", horizon=1, calibration=calibration
    )

    assert interval == {
        "lower": 0.0,
        "upper": 29.0,
        "coverage": 0.95,
        "observations": 19,
        "scope": "1-3",
        "method": "rolling_split_conformal_absolute_error",
    }


def test_historical_errors_use_latest_baseline_forecast_only(tmp_path) -> None:
    with Warehouse(tmp_path / "conformal.duckdb") as warehouse:
        warehouse.connection.execute("DROP VIEW training_day_quality")
        warehouse.connection.execute("""
            CREATE TABLE training_day_quality AS
            SELECT DATE '2026-01-05' AS sale_date,
                   10000.0 AS cleaned_net_sales,
                   TRUE AS is_baseline_eligible
        """)
        common = (
            "batch-a", date(2026, 1, 5), 8_000.0, None, None, "model:xgb",
            datetime(2026, 1, 4, 5, tzinfo=timezone.utc), 1, None,
        )
        newer = (
            "batch-b", date(2026, 1, 5), 9_000.0, None, None, "model:xgb",
            datetime(2026, 1, 4, 6, tzinfo=timezone.utc), 1, None,
        )
        warehouse.connection.executemany(
            "INSERT INTO demand_forecast_daily VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [common, newer],
        )

        errors = load_historical_errors(
            warehouse.connection, before_date=date(2026, 1, 6)
        )

    assert len(errors["xgb"]) == 1
    assert errors["xgb"][0]["residual"] == 1_000


def test_forecast_payload_includes_model_intervals(monkeypatch, tmp_path) -> None:
    calibration = build_calibration({
        model: [
            {"date": date(2026, 1, index + 1), "horizon": 1, "residual": 100}
            for index in range(19)
        ]
        for model in ("xgb", "summer_xgb", "tft")
    })
    monkeypatch.setattr(
        "cafecaster.production_forecast.calibration_for_forecast",
        lambda *args, **kwargs: calibration,
    )
    with Warehouse(tmp_path / "payload.duckdb") as warehouse:
        payload = build_forecast_payload(
            warehouse.connection,
            [DailyDemand(date(2026, 7, 15), 0)],
            np.asarray([1_000.0]),
            np.asarray([1_100.0]),
            summer_xgb_values=np.asarray([1_200.0]),
            model_metadata={
                "model_id": "test-model",
                "trained_at": "2026-07-14T00:00:00+00:00",
                "trained_through": "2026-07-14",
            },
        )

    assert payload["days"][0]["prediction_intervals"]["xgb"]["lower"] == 900
    assert payload["days"][0]["prediction_intervals"]["summer_xgb"]["upper"] == 1_300
    assert payload["prediction_interval_method"]["target_coverage"] == 0.95
