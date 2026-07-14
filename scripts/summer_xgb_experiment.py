from __future__ import annotations

from datetime import date
import json
from pathlib import Path

import numpy as np

from cafecaster.config import EnrichmentSettings
from cafecaster.forecasting import (
    BacktestConfig,
    TrainingWindowModel,
    XGBDemandModel,
    backtest_folds,
    folds_for_origins,
    load_daily_demand,
    metrics,
)
from cafecaster.storage import Warehouse
from cafecaster.summer_forecast import (
    SummerXGBDemandModel,
    every_fourth_day_holdout,
    walk_forward_folds,
)


OUTPUT = Path("artifacts/forecasting/summer-xgb-2026.json")
PARAMETERS = {
    "prediction_length": 16,
    "objective": "reg:squarederror",
    "learning_rate": 0.01,
    "n_estimators": 1800,
    "max_depth": 4,
    "min_child_weight": 10.0,
    "subsample": 0.8,
    "colsample_bytree": 0.65,
    "reg_alpha": 5.0,
    "reg_lambda": 100.0,
    "n_jobs": 4,
}


def models():
    global_base = XGBDemandModel(
        4, weather=True, **PARAMETERS
    )
    global_model = TrainingWindowModel(global_base, 730)
    global_model.name = "xgb_global_tuned"
    return [global_model, SummerXGBDemandModel(**PARAMETERS)]


def grouped_summary(predictions: list[dict], dates: tuple[date, ...]) -> list[dict]:
    result = []
    for cycle, cycle_dates in enumerate((dates[:7], dates[7:]), start=1):
        allowed = {value.isoformat() for value in cycle_dates}
        for model in sorted({row["model"] for row in predictions}):
            selected = [
                row for row in predictions
                if row["model"] == model and row["target_date"] in allowed
            ]
            actual = np.asarray([row["actual"] for row in selected])
            predicted = np.asarray([row["predicted"] for row in selected])
            result.append({
                "cycle": cycle, "model": model, "observations": len(selected),
                **metrics(actual, predicted, 600.0),
            })
    return result


def main() -> None:
    settings = EnrichmentSettings.from_env()
    with Warehouse(settings.db_path) as warehouse:
        rows = load_daily_demand(warehouse.connection)

    selected_dates = every_fourth_day_holdout(rows, year=2026, count=14)
    sampled = backtest_folds(
        walk_forward_folds(rows, selected_dates), models(),
        BacktestConfig(horizon_days=1),
    )
    rolling_origins = (date(2026, 5, 11), date(2026, 6, 1), date(2026, 6, 22))
    rolling = backtest_folds(
        folds_for_origins(rows, rolling_origins, 16), models(),
        BacktestConfig(horizon_days=16),
    )
    sampled_payload = sampled.to_dict()
    payload = {
        "experiment": {
            "season": "April 15 through September 15",
            "weather_backtest": "observed_oracle",
            "sample_rule": "14 observed 2026 dates, every fourth day, latest complete Monday start",
            "selected_dates": [value.isoformat() for value in selected_dates],
            "selected_weekdays": [value.strftime("%A") for value in selected_dates],
            "rolling_origins": [value.isoformat() for value in rolling_origins],
        },
        "sampled_day_walk_forward": sampled_payload,
        "sampled_day_cycles": grouped_summary(
            list(sampled_payload["predictions"]), selected_dates
        ),
        "rolling_16_day": rolling.to_dict(),
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({
        "selected_dates": payload["experiment"]["selected_dates"],
        "sampled_summary": sampled_payload["summary"],
        "sampled_cycles": payload["sampled_day_cycles"],
        "rolling_summary": payload["rolling_16_day"]["summary"],
    }, indent=2))


if __name__ == "__main__":
    main()
