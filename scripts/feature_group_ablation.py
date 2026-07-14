from __future__ import annotations

import argparse
from pathlib import Path

from cafecaster.config import EnrichmentSettings
from cafecaster.forecasting import (
    BacktestConfig,
    DEFAULT_DROPPED_FEATURES,
    TrainingWindowModel,
    XGBDemandModel,
    backtest_folds,
    latest_holdout_folds,
    load_daily_demand,
    random_origin_folds,
)
from cafecaster.storage import Warehouse


parser = argparse.ArgumentParser()
parser.add_argument(
    "--study", choices=("group", "single", "median", "weekday-trend"),
    default="group",
)
parser.add_argument("--evaluation", choices=("random", "latest"), default="random")
args = parser.parse_args()

settings = EnrichmentSettings.from_env()
with Warehouse(settings.db_path) as warehouse:
    rows = load_daily_demand(warehouse.connection)

config = BacktestConfig(horizon_days=16, min_train_days=365)
if args.evaluation == "latest":
    folds = latest_holdout_folds(rows, holdout_days=84, horizon_days=16)
else:
    folds = random_origin_folds(
        rows, count=12, horizon_days=16, min_train_days=365,
        exclude_latest_days=84, seed=2026,
    )
studies = {
    "group": {
        "full": (),
        "no_short_lags": ("lag_1", "lag_2", "lag_7", "lag_14", "lag_21", "lag_35"),
        "annual_order_1": tuple(
            f"annual_{kind}_{order}"
            for order in range(2, 5)
            for kind in ("sin", "cos")
        ),
        "no_calendar_edges": (
            "is_observance", "is_before_public_holiday", "is_after_public_holiday",
            "is_month_start", "is_month_end",
        ),
        "no_horizon": ("horizon",),
        "no_weekday_mean_8": ("weekday_mean_8",),
    },
    "single": {
        "no_lag_1_2": ("lag_1", "lag_2"),
        "no_lag_7": ("lag_7",),
        "no_weekday_2": ("weekday_2",),
        "no_before_public_holiday": ("is_before_public_holiday",),
    },
    "median": {
        "means_only": (),
        "add_weekday_median_4": ("weekday_median_4",),
        "add_weekday_median_8": ("weekday_median_8",),
        "add_both_weekday_medians": ("weekday_median_4", "weekday_median_8"),
    },
    "weekday-trend": {
        "with_weekday_trend": (),
        "without_weekday_trend": ("weekday_trend_ratio_4v4",),
    },
}
models = []
for name, changed_features in studies[args.study].items():
    if args.study == "median":
        dropped = tuple(
            feature for feature in DEFAULT_DROPPED_FEATURES
            if feature not in changed_features
        )
    else:
        dropped = DEFAULT_DROPPED_FEATURES + changed_features
    model = XGBDemandModel(
        4, weather=True, prediction_length=16, objective="reg:squarederror",
        learning_rate=0.03, n_estimators=300, max_depth=3,
        drop_features=dropped,
    )
    wrapped = TrainingWindowModel(model, 730)
    wrapped.name = name
    models.append(wrapped)

result = backtest_folds(folds, models, config)
suffix = "" if args.evaluation == "random" else "-latest"
result.write_json(Path(f"artifacts/forecasting/feature-{args.study}-ablation{suffix}.json"))
for row in result.summary():
    print(row["model"], round(row["mae"]), round(row["wape"] * 100, 2), round(row["bias"] * 100, 2))
