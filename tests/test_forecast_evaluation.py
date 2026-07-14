from datetime import datetime, timezone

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
        ])

        result = load_forecast_evaluation(warehouse.connection)

    assert result["stored_forecasts"] == 4
    assert result["days"] == [{
        "date": "2026-07-01",
        "actual": 6000.0,
        "forecast_1": 5500.0,
        "forecast_3": 6500.0,
        "forecast_10": 7000.0,
    }]
    assert result["metrics"]["1"]["mae"] == 500.0
    assert result["metrics"]["3"]["mae"] == 500.0
    assert result["metrics"]["10"]["mae"] == 1000.0
