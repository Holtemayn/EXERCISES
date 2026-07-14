from cafecaster.operations import _store_forecasts, _training_allowed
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


def test_forecast_runs_are_kept_as_separate_historical_batches(tmp_path) -> None:
    with Warehouse(tmp_path / "forecast-history.duckdb") as warehouse:
        base_days = [{
            "date": "2026-07-15",
            "horizon": 1,
            "xgb": 12_000.0,
            "tft": 11_500.0,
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

    assert len(rows) == 4
    assert {row[1] for row in rows} == {1}
    assert {row[2] for row in rows} == {11_500.0, 11_900.0, 12_000.0, 12_400.0}
