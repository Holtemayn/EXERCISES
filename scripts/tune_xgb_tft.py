from __future__ import annotations

import argparse
from datetime import timedelta
import json
from pathlib import Path
import random
import time

import numpy as np

from article_model_benchmark import (
    HORIZON,
    forecast_tft,
    impute_training_target,
    regular_frame,
    selected_predictions,
)
from cafecaster.config import EnrichmentSettings
from cafecaster.forecasting import (
    BacktestConfig,
    TrainingWindowModel,
    XGBDemandModel,
    backtest_folds,
    latest_holdout_folds,
    load_daily_demand,
    metrics,
    random_origin_folds,
)
from cafecaster.storage import Warehouse


WINDOW_DAYS = 730


def write_artifact(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def xgb_configurations(count: int, seed: int) -> list[dict]:
    configurations = [{
        "objective": "reg:squarederror", "learning_rate": 0.03,
        "n_estimators": 300, "max_depth": 3, "min_child_weight": 10.0,
        "subsample": 0.8, "colsample_bytree": 0.8,
        "reg_alpha": 1.0, "reg_lambda": 10.0,
    }]
    rng = random.Random(seed)
    rates = [0.01, 0.02, 0.03, 0.05, 0.08]
    base_estimators = {0.01: 1200, 0.02: 800, 0.03: 600, 0.05: 400, 0.08: 300}
    seen = {json.dumps(configurations[0], sort_keys=True)}
    while len(configurations) < count:
        rate = rng.choice(rates)
        config = {
            "objective": rng.choice(["reg:squarederror", "reg:absoluteerror"]),
            "learning_rate": rate,
            "n_estimators": int(base_estimators[rate] * rng.choice([0.75, 1.0, 1.5])),
            "max_depth": rng.choice([2, 3, 4, 5]),
            "min_child_weight": rng.choice([3.0, 5.0, 10.0, 20.0, 40.0]),
            "subsample": rng.choice([0.65, 0.8, 0.9, 1.0]),
            "colsample_bytree": rng.choice([0.65, 0.8, 0.9, 1.0]),
            "reg_alpha": rng.choice([0.0, 1.0, 5.0, 10.0]),
            "reg_lambda": rng.choice([1.0, 5.0, 10.0, 30.0, 100.0]),
        }
        key = json.dumps(config, sort_keys=True)
        if key not in seen:
            seen.add(key)
            configurations.append(config)
    return configurations


def evaluate_xgb(rows, folds, parameters: dict, *, predictions: bool = False) -> dict:
    model = TrainingWindowModel(XGBDemandModel(
        4, weather=True, prediction_length=HORIZON, n_jobs=4, **parameters,
    ), WINDOW_DAYS)
    model.name = "xgb_tuned"
    result = backtest_folds(folds, [model], BacktestConfig(horizon_days=HORIZON))
    summary = result.summary()[0]
    return {**summary, "predictions": result.predictions if predictions else None}


def tune_xgb(rows, output: Path, trials: int, folds_count: int) -> dict:
    folds = random_origin_folds(
        rows, count=folds_count, horizon_days=HORIZON, min_train_days=730,
        exclude_latest_days=84, seed=2026,
    )
    configurations = xgb_configurations(trials, 2026)
    results = []
    payload = {
        "model": "xgb", "selection_metric": "mae",
        "tuning_origins": [fold.origin.isoformat() for fold in folds],
        "latest_holdout_used_for_selection": False,
        "trials": results,
    }
    for index, parameters in enumerate(configurations, start=1):
        started = time.perf_counter()
        result = evaluate_xgb(rows, folds, parameters)
        record = {
            "trial": index, "parameters": parameters,
            "mae": result["mae"], "wape": result["wape"],
            "bias": result["bias"], "elapsed_seconds": time.perf_counter() - started,
        }
        results.append(record)
        payload["trials"] = sorted(results, key=lambda row: row["mae"])
        write_artifact(output, payload)
        print(f"xgb {index}/{len(configurations)} mae={record['mae']:.0f}", flush=True)
    best = min(results, key=lambda row: row["mae"])
    latest = latest_holdout_folds(rows, holdout_days=84, horizon_days=HORIZON)
    holdout = evaluate_xgb(rows, latest, best["parameters"], predictions=True)
    payload["selected"] = best
    payload["latest_holdout"] = holdout
    write_artifact(output, payload)
    return payload


def tft_configurations(count: int, seed: int) -> list[dict]:
    configurations = [{
        "input_size": 112, "hidden_size": 32, "attention_head_size": 4,
        "hidden_continuous_size": 16, "dropout": 0.1,
        "learning_rate": 1e-3, "random_seed": 2026,
    }]
    rng = random.Random(seed)
    seen = {json.dumps(configurations[0], sort_keys=True)}
    while len(configurations) < count:
        hidden = rng.choice([16, 32, 64])
        config = {
            "input_size": rng.choice([56, 84, 112, 168]),
            "hidden_size": hidden,
            "attention_head_size": rng.choice([1, 2, 4]),
            "hidden_continuous_size": rng.choice([8, 16, min(32, hidden)]),
            "dropout": rng.choice([0.05, 0.1, 0.2, 0.3]),
            "learning_rate": rng.choice([3e-4, 7e-4, 1e-3, 2e-3, 3e-3]),
            "random_seed": 2026,
        }
        key = json.dumps(config, sort_keys=True)
        if key not in seen:
            seen.add(key)
            configurations.append(config)
    return configurations


def evaluate_tft(rows, folds, parameters: dict, max_steps: int, *, keep_predictions=False) -> dict:
    actual_parts = []
    prediction_parts = []
    predictions = []
    for fold in folds:
        start = fold.origin - timedelta(days=WINDOW_DAYS)
        train = impute_training_target(regular_frame(
            rows, start, fold.origin - timedelta(days=1)
        ))
        future = regular_frame(
            rows, fold.origin, fold.origin + timedelta(days=HORIZON - 1)
        )
        values = forecast_tft(train, future, max_steps, parameters)
        actual, predicted = selected_predictions(values, fold.origin, fold.test)
        actual_parts.append(actual)
        prediction_parts.append(predicted)
        if keep_predictions:
            predictions.extend({
                "fold": fold.fold_number, "origin": fold.origin.isoformat(),
                "target_date": row.demand_date.isoformat(),
                "actual": row.net_sales, "predicted": float(estimate),
            } for row, estimate in zip(fold.test, predicted, strict=True))
    actual = np.concatenate(actual_parts)
    predicted = np.concatenate(prediction_parts)
    return {
        "observations": len(actual), **metrics(actual, predicted, 800.0),
        "predictions": predictions if keep_predictions else None,
    }


def tune_tft(rows, output: Path, trials: int) -> dict:
    origins = random_origin_folds(
        rows, count=11, horizon_days=HORIZON, min_train_days=730,
        exclude_latest_days=84, seed=2026,
    )
    stage_one_folds = origins[:3]
    stage_two_folds = origins[3:]
    configurations = tft_configurations(trials, 2026)
    payload = {
        "model": "tft", "selection_metric": "mae",
        "latest_holdout_used_for_selection": False,
        "stage_one": {"max_steps": 150, "origins": [f.origin.isoformat() for f in stage_one_folds], "trials": []},
        "stage_two": {"max_steps": 500, "origins": [f.origin.isoformat() for f in stage_two_folds], "trials": []},
    }
    for index, parameters in enumerate(configurations, start=1):
        started = time.perf_counter()
        result = evaluate_tft(rows, stage_one_folds, parameters, 150)
        record = {
            "trial": index, "parameters": parameters,
            "mae": result["mae"], "wape": result["wape"], "bias": result["bias"],
            "elapsed_seconds": time.perf_counter() - started,
        }
        payload["stage_one"]["trials"].append(record)
        payload["stage_one"]["trials"].sort(key=lambda row: row["mae"])
        write_artifact(output, payload)
        print(f"tft stage1 {index}/{len(configurations)} mae={record['mae']:.0f}", flush=True)
    finalists = payload["stage_one"]["trials"][:4]
    for index, finalist in enumerate(finalists, start=1):
        started = time.perf_counter()
        result = evaluate_tft(rows, stage_two_folds, finalist["parameters"], 500)
        record = {
            "source_trial": finalist["trial"], "parameters": finalist["parameters"],
            "mae": result["mae"], "wape": result["wape"], "bias": result["bias"],
            "elapsed_seconds": time.perf_counter() - started,
        }
        payload["stage_two"]["trials"].append(record)
        payload["stage_two"]["trials"].sort(key=lambda row: row["mae"])
        write_artifact(output, payload)
        print(f"tft stage2 {index}/{len(finalists)} mae={record['mae']:.0f}", flush=True)
    best = payload["stage_two"]["trials"][0]
    latest = latest_holdout_folds(rows, holdout_days=84, horizon_days=HORIZON)
    holdout = evaluate_tft(
        rows, latest, best["parameters"], 500, keep_predictions=True
    )
    payload["selected"] = best
    payload["latest_holdout"] = holdout
    write_artifact(output, payload)
    return payload


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=("xgb", "tft"), required=True)
    parser.add_argument("--trials", type=int)
    parser.add_argument("--folds", type=int, default=10)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    settings = EnrichmentSettings.from_env()
    with Warehouse(settings.db_path) as warehouse:
        rows = load_daily_demand(warehouse.connection)
    if args.model == "xgb":
        output = args.output or Path("artifacts/forecasting/xgb-large-tuning.json")
        payload = tune_xgb(rows, output, args.trials or 40, args.folds)
    else:
        output = args.output or Path("artifacts/forecasting/tft-large-tuning.json")
        payload = tune_tft(rows, output, args.trials or 12)
    selected = payload["selected"]
    holdout = payload["latest_holdout"]
    print(json.dumps({
        "selected": selected,
        "latest_holdout": {key: value for key, value in holdout.items() if key != "predictions"},
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
