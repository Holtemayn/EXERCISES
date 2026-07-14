from datetime import date, datetime
import json
from zoneinfo import ZoneInfo

from cafecaster.operations import (
    _forecast_generated_on,
    _store_forecasts,
    _training_allowed,
    build_dashboard_from_state,
    run_daily_pipeline,
)
from cafecaster.storage import Warehouse


def test_training_is_disabled_by_default(monkeypatch) -> None:
    monkeypatch.delenv("CAFECASTER_ALLOW_TRAINING", raising=False)

    assert _training_allowed(False) is False


def test_training_requires_explicit_opt_in(monkeypatch) -> None:
    monkeypatch.setenv("CAFECASTER_ALLOW_TRAINING", "true")

    assert _training_allowed(False) is True


def test_force_retrain_is_an_explicit_opt_in(monkeypatch) -> None:
    monkeypatch.setenv("CAFECASTER_ALLOW_TRAINING", "false")

    assert _training_allowed(True) is True


def test_training_is_never_allowed_on_railway(monkeypatch) -> None:
    monkeypatch.setenv("RAILWAY_PROJECT_ID", "cafecaster-production")
    monkeypatch.setenv("CAFECASTER_ALLOW_TRAINING", "true")

    assert _training_allowed(False) is False
    assert _training_allowed(True) is False


def test_dashboard_startup_applies_configured_staffing_target(
    monkeypatch, tmp_path
) -> None:
    database = tmp_path / "startup.duckdb"
    forecast = tmp_path / "forecast.json"
    forecast.write_text("{}", encoding="utf-8")
    with Warehouse(database) as warehouse:
        warehouse.connection.execute("""
            UPDATE staffing_rules SET revenue_per_staff_hour_target = 600
            WHERE rule_set_id = 'default'
        """)
    monkeypatch.setenv("CAFECASTER_DB_PATH", str(database))
    monkeypatch.setenv("CAFECASTER_FORECAST_PATH", str(forecast))
    monkeypatch.setenv("STAFFING_REVENUE_PER_HOUR_TARGET", "800")
    monkeypatch.setattr("cafecaster.operations._build_dashboard", lambda *args: None)

    result = build_dashboard_from_state()

    with Warehouse(database) as warehouse:
        target = warehouse.connection.execute("""
            SELECT revenue_per_staff_hour_target FROM staffing_rules
            WHERE rule_set_id = 'default'
        """).fetchone()[0]
    assert target == 800
    assert result["staffing_target"] == "800.0"


def test_forecast_runs_are_kept_as_separate_historical_batches(tmp_path) -> None:
    with Warehouse(tmp_path / "forecast-history.duckdb") as warehouse:
        base_days = [{
            "date": "2026-07-15",
            "horizon": 1,
            "xgb": 12_000.0,
            "summer_xgb": 12_300.0,
            "tft": 11_500.0,
            "explanations": {
                "xgb": {"method": "TreeSHAP", "baseline": 10_000.0},
                "summer_xgb": {"method": "TreeSHAP", "baseline": 10_500.0},
                "tft": {"method": "TFT variable selection"},
            },
        }]
        _store_forecasts(warehouse.connection, {
            "generated_at": "2026-07-14T05:00:00+00:00",
            "model_version": "summer-v1",
            "days": base_days,
        }, [])
        _store_forecasts(warehouse.connection, {
            "generated_at": "2026-07-14T06:00:00+00:00",
            "model_version": "summer-v1",
            "days": [{**base_days[0], "xgb": 12_400.0, "tft": 11_900.0}],
        }, [])

        rows = warehouse.connection.execute("""
            SELECT model_version, forecast_horizon, predicted_net_sales
            FROM demand_forecast_daily
            ORDER BY created_at, model_version
        """).fetchall()

    assert len(rows) == 6
    assert {row[1] for row in rows} == {1}
    assert {row[2] for row in rows} == {
        11_500.0, 11_900.0, 12_000.0, 12_300.0, 12_400.0,
    }

    with Warehouse(tmp_path / "forecast-history.duckdb") as warehouse:
        methods = warehouse.connection.execute("""
            SELECT explanation->>'method'
            FROM demand_forecast_daily
            ORDER BY model_version
        """).fetchall()
    assert {row[0] for row in methods} == {"TreeSHAP", "TFT variable selection"}


def test_forecast_guard_detects_the_copenhagen_run_date(tmp_path) -> None:
    with Warehouse(tmp_path / "forecast-guard.duckdb") as warehouse:
        _store_forecasts(warehouse.connection, {
            "generated_at": "2026-07-14T23:30:00+00:00",
            "model_version": "summer-v1",
            "days": [{
                "date": "2026-07-16", "horizon": 1,
                "xgb": 12_000.0, "tft": 11_500.0,
            }],
        }, [])

        assert _forecast_generated_on(
            warehouse.connection, date(2026, 7, 15)
        )
        assert not _forecast_generated_on(
            warehouse.connection, date(2026, 7, 14)
        )


def test_daily_pipeline_does_not_forecast_twice_on_the_same_day(
    monkeypatch, tmp_path
) -> None:
    database = tmp_path / "daily.duckdb"
    forecast = tmp_path / "forecast" / "latest.json"
    forecast.parent.mkdir()
    payload = {
        "generated_at": "2026-07-15T02:15:00+00:00",
        "model_version": "summer-v1",
        "forecast_from": "2026-07-15",
        "forecast_through": "2026-07-30",
        "days": [{
            "date": "2026-07-15", "horizon": 1,
            "xgb": 12_000.0, "tft": 11_500.0,
        }],
    }
    forecast.write_text(json.dumps(payload), encoding="utf-8")
    with Warehouse(database) as warehouse:
        _store_forecasts(warehouse.connection, payload, [])

    monkeypatch.setenv("CAFECASTER_DB_PATH", str(database))
    monkeypatch.setenv("CAFECASTER_FORECAST_PATH", str(forecast))
    monkeypatch.setenv("CAFECASTER_MODEL_DIR", str(tmp_path / "models"))

    def unexpected_forecast(*args, **kwargs):
        raise AssertionError("forecast must not run twice")

    monkeypatch.setattr(
        "cafecaster.operations.predict_from_registry", unexpected_forecast
    )
    result = run_daily_pipeline(
        now=datetime(2026, 7, 15, 4, 15, tzinfo=ZoneInfo("Europe/Copenhagen")),
        sync=False,
        build_dashboard=False,
    )

    assert result["forecast_skipped"] == "already_generated_today"
