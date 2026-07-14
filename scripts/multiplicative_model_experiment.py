from __future__ import annotations

from datetime import timedelta
import json
from pathlib import Path

import numpy as np

from cafecaster.config import EnrichmentSettings
from cafecaster.forecasting import (
    BacktestConfig,
    TrainingWindowModel,
    XGBDemandModel,
    backtest_folds,
    load_daily_demand,
    random_origin_folds,
)
from cafecaster.multiplicative_forecast import MultiplicativeWeatherModel
from cafecaster.production_forecast import XGB_PARAMETERS
from cafecaster.storage import Warehouse
from cafecaster.summer_forecast import every_fourth_day_holdout, walk_forward_folds


OUTPUT = Path("artifacts/forecasting/multiplicative-components-study.json")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def models() -> list:
    current = TrainingWindowModel(
        XGBDemandModel(
            4,
            weather=True,
            prediction_length=16,
            n_jobs=4,
            **XGB_PARAMETERS,
        ),
        730,
    )
    current.name = "xgb_current_tuned"
    return [
        current,
        MultiplicativeWeatherModel(
            annual_fourier_order=3,
            weather_estimators=400,
            weather_max_depth=2,
            n_jobs=4,
        ),
    ]


def component_diagnostics(model, rows) -> dict:
    origin = rows[-1].demand_date + timedelta(days=1)
    model.fit(tuple(rows), origin)
    components = model.predict_components(tuple(rows))
    weather = components["weather_factor"]
    return {
        "weekday_annual_growth": {
            WEEKDAYS[weekday]: value
            for weekday, value in model.weekday_annual_growth().items()
        },
        "weather_factor": {
            "minimum": float(np.min(weather)),
            "p10": float(np.quantile(weather, 0.10)),
            "median": float(np.median(weather)),
            "p90": float(np.quantile(weather, 0.90)),
            "maximum": float(np.max(weather)),
        },
        "calibration_factor": model.calibration_factor,
    }


def main() -> None:
    settings = EnrichmentSettings.from_env()
    with Warehouse(settings.db_path) as warehouse:
        rows = load_daily_demand(warehouse.connection)

    selected_dates = every_fourth_day_holdout(rows, year=2026, count=14)
    selected = backtest_folds(
        walk_forward_folds(rows, selected_dates),
        models(),
        BacktestConfig(horizon_days=1, staffing_target=800.0),
    )
    historical = backtest_folds(
        random_origin_folds(
            rows,
            count=8,
            horizon_days=16,
            min_train_days=730,
            exclude_latest_days=84,
            seed=42,
        ),
        models(),
        BacktestConfig(horizon_days=16, staffing_target=800.0),
    )
    multiplicative = MultiplicativeWeatherModel(
        annual_fourier_order=3,
        weather_estimators=400,
        weather_max_depth=2,
        n_jobs=4,
    )
    payload = {
        "experiment": {
            "purpose": "Separate multiplicative weekday, year-trend and weather effects",
            "target_transform": "natural log",
            "weather_training": "five-fold interleaved cross-fitted structural residuals inside each training window",
            "weather_backtest": "observed weather oracle",
            "selected_2026_dates": [value.isoformat() for value in selected_dates],
            "selected_weekdays": [value.strftime("%A") for value in selected_dates],
            "selected_rule": "14 walk-forward targets, every fourth day, latest complete Monday start",
            "historical_random_origins": 8,
        },
        "selected_14_days": selected.to_dict(),
        "historical_origins": historical.to_dict(),
        "components_full_history": component_diagnostics(multiplicative, rows),
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({
        "selected_14_days": selected.summary(),
        "historical_origins": historical.summary(),
        "components_full_history": payload["components_full_history"],
        "output": str(OUTPUT),
    }, indent=2))


if __name__ == "__main__":
    main()
