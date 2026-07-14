from __future__ import annotations

import argparse
from datetime import date, timedelta
import json
import logging
import math
import os
from pathlib import Path
import time
import warnings

os.environ.setdefault("MPLCONFIGDIR", "/tmp/cafecaster-matplotlib")
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

import numpy as np
import pandas as pd

from cafecaster.config import EnrichmentSettings
from cafecaster.forecasting import (
    BacktestConfig,
    TrainingWindowModel,
    XGBDemandModel,
    latest_holdout_folds,
    load_daily_demand,
    metrics,
)
from cafecaster.storage import Warehouse


HORIZON = 16
WINDOW_DAYS = 730
FUTURE_EXOG = [
    "weekday_sin", "weekday_cos", "annual_sin", "annual_cos",
    "is_public_holiday", "is_observance", "is_vacation",
    "temperature_max", "precipitation_sum", "sunshine_hours", "wind_speed_mean",
]


def regular_frame(rows, start: date, end: date) -> pd.DataFrame:
    by_date = {row.demand_date: row for row in rows}
    dates = pd.date_range(start, end, freq="D")
    records = []
    for timestamp in dates:
        current = timestamp.date()
        row = by_date.get(current)
        day = (current - date(2020, 1, 1)).days
        iso_week = current.isocalendar().week
        records.append({
            "ds": timestamp,
            "y": np.nan if row is None else row.net_sales,
            "weekday_sin": math.sin(2 * math.pi * current.weekday() / 7),
            "weekday_cos": math.cos(2 * math.pi * current.weekday() / 7),
            "annual_sin": math.sin(2 * math.pi * day / 365.25),
            "annual_cos": math.cos(2 * math.pi * day / 365.25),
            "is_public_holiday": float(row.is_public_holiday) if row else 0.0,
            "is_observance": float(row.is_observance) if row else 0.0,
            "is_vacation": float(
                iso_week in {7, 42} or 27 <= iso_week <= 32
                or (current.month == 12 and current.day >= 20)
                or (current.month == 1 and current.day <= 5)
            ),
            "temperature_max": np.nan if row is None else row.temperature_max,
            "precipitation_sum": np.nan if row is None else row.precipitation_sum,
            "sunshine_hours": np.nan if row is None else row.sunshine_hours,
            "wind_speed_mean": np.nan if row is None else row.wind_speed_mean,
        })
    frame = pd.DataFrame(records)
    weather = ["temperature_max", "precipitation_sum", "sunshine_hours", "wind_speed_mean"]
    frame[weather] = frame[weather].interpolate(limit_direction="both").fillna(0.0)
    return frame


def impute_training_target(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    # Event and rejected days are not treated as observations. A neutral weekday
    # median maintains a regular grid without teaching the model the event outcome.
    weekday = result["ds"].dt.weekday
    medians = result.groupby(weekday)["y"].transform("median")
    result["y"] = result["y"].fillna(medians).interpolate(limit_direction="both")
    return result


def selected_predictions(values: np.ndarray, origin: date, test) -> tuple[np.ndarray, np.ndarray]:
    mapping = {
        origin + timedelta(days=index): max(0.0, float(value))
        for index, value in enumerate(values)
    }
    actual = np.asarray([row.net_sales for row in test], dtype=float)
    predicted = np.asarray([mapping[row.demand_date] for row in test], dtype=float)
    return actual, predicted


def forecast_arima(train: pd.DataFrame) -> np.ndarray:
    from statsmodels.tsa.arima.model import ARIMA

    fitted = ARIMA(train["y"], order=(2, 1, 2), trend="t").fit()
    return np.asarray(fitted.forecast(HORIZON), dtype=float)


def forecast_sarimax(train: pd.DataFrame, future: pd.DataFrame) -> np.ndarray:
    from statsmodels.tsa.statespace.sarimax import SARIMAX

    fitted = SARIMAX(
        train["y"], exog=train[FUTURE_EXOG], order=(1, 1, 1),
        seasonal_order=(1, 0, 1, 7), trend="t",
        enforce_stationarity=False, enforce_invertibility=False,
    ).fit(disp=False, maxiter=150)
    return np.asarray(fitted.forecast(HORIZON, exog=future[FUTURE_EXOG]), dtype=float)


def forecast_prophet(train: pd.DataFrame, future: pd.DataFrame) -> np.ndarray:
    from prophet import Prophet

    model = Prophet(
        weekly_seasonality=True, yearly_seasonality=True, daily_seasonality=False,
        changepoint_prior_scale=0.05, interval_width=0.8,
    )
    model.add_country_holidays(country_name="DK")
    for column in FUTURE_EXOG:
        model.add_regressor(column, standardize=True)
    model.fit(train[["ds", "y", *FUTURE_EXOG]])
    return model.predict(future[["ds", *FUTURE_EXOG]])["yhat"].to_numpy(dtype=float)


def scaled_time_features(train: pd.DataFrame, future: pd.DataFrame):
    mean = train[FUTURE_EXOG].mean()
    scale = train[FUTURE_EXOG].std().replace(0, 1).fillna(1)
    train_features = ((train[FUTURE_EXOG] - mean) / scale).to_numpy(np.float32)
    future_features = ((future[FUTURE_EXOG] - mean) / scale).to_numpy(np.float32)
    return train_features, future_features


def forecast_huggingface(
    name: str, train: pd.DataFrame, future: pd.DataFrame, max_steps: int
) -> np.ndarray:
    import torch
    from transformers import (
        AutoformerConfig, AutoformerForPrediction,
        InformerConfig, InformerForPrediction,
    )

    torch.manual_seed(2026)
    context = 112
    lags = [1, 2, 7, 14, 28]
    past_length = context + max(lags)
    train_features, future_features = scaled_time_features(train, future)
    values = train["y"].to_numpy(np.float32)
    starts = np.arange(past_length, len(values) - HORIZON + 1)
    config_class, model_class = (
        (AutoformerConfig, AutoformerForPrediction)
        if name == "autoformer"
        else (InformerConfig, InformerForPrediction)
    )
    config_kwargs = dict(
        prediction_length=HORIZON, context_length=context, input_size=1,
        lags_sequence=lags, num_time_features=len(FUTURE_EXOG),
        d_model=32, encoder_layers=1, decoder_layers=1,
        encoder_attention_heads=4, decoder_attention_heads=4,
        encoder_ffn_dim=64, decoder_ffn_dim=64,
        dropout=0.1, num_parallel_samples=20,
    )
    if name == "autoformer":
        config_kwargs.update(moving_average=7, label_length=16)
    model = model_class(config_class(**config_kwargs))
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3)
    rng = np.random.default_rng(2026)
    model.train()
    for _ in range(max_steps):
        chosen = rng.choice(starts, size=min(32, len(starts)), replace=False)
        past_values = torch.tensor(np.stack([
            values[index - past_length:index] for index in chosen
        ]))
        past_features = torch.tensor(np.stack([
            train_features[index - past_length:index] for index in chosen
        ]))
        future_values = torch.tensor(np.stack([
            values[index:index + HORIZON] for index in chosen
        ]))
        next_features = torch.tensor(np.stack([
            train_features[index:index + HORIZON] for index in chosen
        ]))
        output = model(
            past_values=past_values,
            past_time_features=past_features,
            past_observed_mask=torch.ones_like(past_values, dtype=torch.bool),
            future_values=future_values,
            future_time_features=next_features,
            future_observed_mask=torch.ones_like(future_values, dtype=torch.bool),
        )
        output.loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        optimizer.step()
        optimizer.zero_grad(set_to_none=True)
    model.eval()
    with torch.no_grad():
        generated = model.generate(
            past_values=torch.tensor(values[-past_length:]).unsqueeze(0),
            past_time_features=torch.tensor(train_features[-past_length:]).unsqueeze(0),
            past_observed_mask=torch.ones((1, past_length), dtype=torch.bool),
            future_time_features=torch.tensor(future_features).unsqueeze(0),
        ).sequences
    return generated.mean(dim=1).squeeze(0).cpu().numpy().astype(float)


def forecast_tft(
    train: pd.DataFrame, future: pd.DataFrame, max_steps: int,
    parameters: dict | None = None,
) -> np.ndarray:
    import lightning.pytorch as pl
    from pytorch_forecasting import TimeSeriesDataSet, TemporalFusionTransformer
    from pytorch_forecasting.data import GroupNormalizer
    from pytorch_forecasting.metrics import MAE

    parameters = parameters or {}
    input_size = int(parameters.get("input_size", 112))
    pl.seed_everything(int(parameters.get("random_seed", 2026)), workers=True)
    training = train[["ds", "y", *FUTURE_EXOG]].copy()
    training["series"] = "cafe"
    training["time_idx"] = np.arange(len(training))
    dataset = TimeSeriesDataSet(
        training, time_idx="time_idx", target="y", group_ids=["series"],
        max_encoder_length=input_size, max_prediction_length=HORIZON,
        time_varying_known_reals=["time_idx", *FUTURE_EXOG],
        time_varying_unknown_reals=["y"],
        target_normalizer=GroupNormalizer(groups=["series"]),
    )
    loader = dataset.to_dataloader(train=True, batch_size=32, num_workers=0)
    model = TemporalFusionTransformer.from_dataset(
        dataset,
        hidden_size=int(parameters.get("hidden_size", 32)),
        attention_head_size=int(parameters.get("attention_head_size", 4)),
        hidden_continuous_size=int(parameters.get("hidden_continuous_size", 16)),
        dropout=float(parameters.get("dropout", 0.1)),
        learning_rate=float(parameters.get("learning_rate", 1e-3)),
        loss=MAE(), log_interval=-1, reduce_on_plateau_patience=20,
    )
    trainer = pl.Trainer(
        max_steps=max_steps, accelerator="cpu", devices=1, logger=False,
        enable_checkpointing=False, enable_progress_bar=False,
        enable_model_summary=False,
    )
    trainer.fit(model, train_dataloaders=loader)
    prediction_data = pd.concat([
        training.iloc[-input_size:],
        future[["ds", *FUTURE_EXOG]].assign(
            y=0.0, series="cafe",
            time_idx=np.arange(len(training), len(training) + HORIZON),
        ),
    ], ignore_index=True)
    prediction_dataset = TimeSeriesDataSet.from_dataset(
        dataset, prediction_data, predict=True, stop_randomization=True,
    )
    prediction_loader = prediction_dataset.to_dataloader(
        train=False, batch_size=1, num_workers=0,
    )
    prediction = model.predict(prediction_loader, mode="prediction")
    return np.asarray(prediction[0], dtype=float)


def forecast_neural(
    train: pd.DataFrame, future: pd.DataFrame, max_steps: int, names: set[str]
) -> dict[str, np.ndarray]:
    forecasts = {}
    for name in sorted(names):
        if name in {"autoformer", "informer"}:
            forecasts[name] = forecast_huggingface(name, train, future, max_steps)
        elif name == "tft":
            forecasts[name] = forecast_tft(train, future, max_steps)
    return forecasts


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--folds", type=int, default=3)
    parser.add_argument("--max-steps", type=int, default=100)
    parser.add_argument(
        "--neural-models", default="autoformer,informer,tft",
        help="Comma-separated subset of autoformer,informer,tft; use none to skip",
    )
    parser.add_argument(
        "--only-neural", action="store_true",
        help="Skip Prophet/statsmodels/XGBoost to isolate PyTorch on macOS",
    )
    parser.add_argument("--output", type=Path, default=Path("artifacts/forecasting/article-model-benchmark.json"))
    args = parser.parse_args()
    requested_neural = {
        name.strip() for name in args.neural_models.split(",")
        if name.strip() and name.strip() != "none"
    }
    logging.getLogger("cmdstanpy").setLevel(logging.WARNING)
    logging.getLogger("pytorch_lightning").setLevel(logging.ERROR)
    warnings.filterwarnings("ignore")

    settings = EnrichmentSettings.from_env()
    with Warehouse(settings.db_path) as warehouse:
        rows = load_daily_demand(warehouse.connection)
    all_folds = latest_holdout_folds(rows, holdout_days=84, horizon_days=HORIZON)
    folds = [fold for fold in all_folds if len(fold.test) >= 12][-args.folds:]
    records = []
    failures = []
    started = time.perf_counter()
    for fold in folds:
        start = fold.origin - timedelta(days=WINDOW_DAYS)
        train_rows = tuple(row for row in fold.train if row.demand_date >= start)
        train = impute_training_target(regular_frame(rows, start, fold.origin - timedelta(days=1)))
        future = regular_frame(rows, fold.origin, fold.origin + timedelta(days=HORIZON - 1))
        forecasts: dict[str, np.ndarray] = {}
        if not args.only_neural:
            for name, function in (("arima", forecast_arima), ("prophet", forecast_prophet)):
                try:
                    forecasts[name] = function(train) if name == "arima" else function(train, future)
                except Exception as exc:
                    failures.append({"model": name, "origin": fold.origin.isoformat(), "error": repr(exc)})
            try:
                forecasts["sarimax"] = forecast_sarimax(train, future)
            except Exception as exc:
                failures.append({"model": "sarimax", "origin": fold.origin.isoformat(), "error": repr(exc)})
        if requested_neural:
            try:
                forecasts.update(forecast_neural(
                    train, future, args.max_steps, requested_neural
                ))
            except Exception as exc:
                failures.append({
                    "model": ",".join(sorted(requested_neural)),
                    "origin": fold.origin.isoformat(), "error": repr(exc),
                })

        if not args.only_neural:
            xgb = TrainingWindowModel(XGBDemandModel(
                4, weather=True, prediction_length=HORIZON,
                objective="reg:squarederror", learning_rate=0.03,
                n_estimators=300, max_depth=3,
            ), WINDOW_DAYS)
            xgb.fit(train_rows, fold.origin)
            forecasts["xgb_weather"] = xgb.predict(fold.test)
        for name, values in forecasts.items():
            if name == "xgb_weather":
                actual = np.asarray([row.net_sales for row in fold.test], dtype=float)
                predicted = np.asarray(values, dtype=float)
            else:
                actual, predicted = selected_predictions(values, fold.origin, fold.test)
            for row, estimate in zip(fold.test, predicted, strict=True):
                records.append({
                    "model": name, "fold": fold.fold_number,
                    "origin": fold.origin.isoformat(), "target_date": row.demand_date.isoformat(),
                    "actual": row.net_sales, "predicted": float(estimate),
                })
        print(f"completed origin {fold.origin}", flush=True)

    summaries = []
    for name in sorted({row["model"] for row in records}):
        selected = [row for row in records if row["model"] == name]
        actual = np.asarray([row["actual"] for row in selected], dtype=float)
        predicted = np.asarray([row["predicted"] for row in selected], dtype=float)
        summaries.append({"model": name, "observations": len(selected), **metrics(actual, predicted, 600.0)})
    summaries.sort(key=lambda row: row["mae"])
    output = {
        "design": {
            "origins": [fold.origin.isoformat() for fold in folds],
            "horizon_days": HORIZON, "training_window_days": WINDOW_DAYS,
            "neural_max_steps": args.max_steps,
            "weather_source": "observed_oracle",
            "missing_training_days": "weekday-median imputation; never scored",
        },
        "summary": summaries, "failures": failures, "predictions": records,
        "elapsed_seconds": time.perf_counter() - started,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"summary": summaries, "failures": failures}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
