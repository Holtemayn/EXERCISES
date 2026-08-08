from datetime import date, datetime, timezone

from cafecaster.forecast_evaluation import load_forecast_evaluation
from cafecaster.storage import Warehouse


def test_stored_forecasts_are_joined_to_actual_sales_by_horizon(tmp_path) -> None:
    with Warehouse(tmp_path / "evaluation.duckdb") as warehouse:
        sold_at = datetime(2026, 7, 1, 10, tzinfo=timezone.utc)
        warehouse.upsert_sales([{
            "id": index,
            "chk": index,
            "unix_timestamp": sold_at.timestamp(),
            "product_id": 100,
            "product": "Coffee",
            "product_group_id": 1,
            "product_group": "Coffee",
            "amount": "1,000",
            "price": "1000,00",
            "discount": "0,00",
        } for index in range(1, 7)])
        created_at = datetime(2026, 6, 30, 4, tzinfo=timezone.utc)
        warehouse.connection.executemany("""
            INSERT INTO demand_forecast_daily (
                forecast_batch_id, target_date, predicted_net_sales,
                prediction_lower, prediction_upper, model_version, created_at,
                forecast_horizon
            ) VALUES (?, DATE '2026-07-01', ?, NULL, NULL, ?, ?, ?)
        """, [
            ("one", 5500, "model:xgb", created_at, 1),
            ("three", 6500, "model:xgb", created_at, 3),
            ("ten", 7000, "model:xgb", created_at, 10),
            ("tft", 100, "model:tft", created_at, 1),
            ("summer", 6200, "model:summer_xgb", created_at, 1),
        ])
        forecast_run_at = datetime(2026, 6, 29, 6, tzinfo=timezone.utc)
        forecast_weather = [{
            "weather_date": date(2026, 7, 1),
            "weather_hour": hour,
            "temperature_2m": 20.0,
            "precipitation": 0.5,
            "sunshine_duration": 1800.0,
            "wind_speed_10m": 4.0,
            "source": "test-forecast",
        } for hour in range(8, 22)]
        actual_weather = [{
            "weather_date": date(2026, 7, 1),
            "weather_hour": hour,
            "temperature_2m": 24.0,
            "precipitation": 0.0,
            "sunshine_duration": 3600.0,
            "wind_speed_10m": 3.0,
            "source": "test-observed",
        } for hour in range(8, 22)]
        warehouse.insert_weather_forecast(forecast_run_at, forecast_weather)
        warehouse.upsert_observed_weather(actual_weather)

        result = load_forecast_evaluation(warehouse.connection)

    assert result["stored_forecasts"] == 5
    day = result["days"][0]
    assert day["date"] == "2026-07-01"
    assert day["actual"] == 6000.0
    assert day["forecast_1"] == 5500.0
    assert day["forecast_3"] == 6500.0
    assert day["forecast_10"] == 7000.0
    assert day["actual_weather"] == {
        "temperature_mean": 24.0,
        "temperature_max": 24.0,
        "precipitation_sum": 0.0,
        "sunshine_hours": 14.0,
        "wind_speed_mean": 3.0,
    }
    assert set(day["forecasts"]) == {"1", "3", "10"}
    assert day["forecasts"]["1"]["value"] == 5500.0
    assert day["forecasts"]["1"]["weather"] == {
        "temperature_mean": 20.0,
        "temperature_max": 20.0,
        "precipitation_sum": 7.0,
        "sunshine_hours": 7.0,
        "wind_speed_mean": 4.0,
    }
    assert datetime.fromisoformat(
        day["forecasts"]["1"]["weather_run_at"]
    ) == forecast_run_at
    assert result["metrics"]["1"]["mae"] == 500.0
    assert result["metrics"]["3"]["mae"] == 500.0
    assert result["metrics"]["10"]["mae"] == 1000.0
    assert result["model_days"] == [{
        "date": "2026-07-01", "actual": 6000.0,
        "xgb": 5500.0, "summer_xgb": 6200.0, "tft": 100.0,
    }]
    assert result["model_metrics"]["xgb"]["mae"] == 500.0
    assert result["model_metrics"]["summer_xgb"]["mae"] == 200.0
    assert result["model_metrics"]["tft"]["mae"] == 5900.0
