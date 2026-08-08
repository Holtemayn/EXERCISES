from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Callable

import numpy as np

from .conformal import calibration_for_forecast, prediction_interval

from .forecasting import DailyDemand, TrainingWindowModel, XGBDemandModel, load_daily_demand
from .summer_forecast import is_summer_date


HORIZON_DAYS = 15
TRAINING_WINDOW_DAYS = 730
MODEL_VERSION = "daily-triple-v1"
XGB_VERSION = "xgb-tuned-v1"
SUMMER_XGB_VERSION = "xgb-summer-v1"
TFT_VERSION = "tft-tuned-v1"

XGB_PARAMETERS = {
    "objective": "reg:squarederror",
    "learning_rate": 0.01,
    "n_estimators": 1800,
    "max_depth": 4,
    "min_child_weight": 10.0,
    "subsample": 0.8,
    "colsample_bytree": 0.65,
    "reg_alpha": 5.0,
    "reg_lambda": 100.0,
}

TFT_PARAMETERS = {
    "input_size": 168,
    "hidden_size": 16,
    "attention_head_size": 2,
    "hidden_continuous_size": 16,
    "dropout": 0.2,
    "learning_rate": 0.002,
    "max_steps": 500,
    "random_seed": 2026,
}

MODEL_EVALUATION = {
    "xgb": {
        "label": "Hovedforecast-XGB",
        "role": "Hovedforecast",
        "version": XGB_VERSION,
        "average_mae": 5227.1784,
        "average_wape": 0.193959,
        "average_evaluation": "10 tidsserie-folds",
        "latest_holdout_mae": 7782.6259,
        "latest_holdout_wape": 0.169064,
    },
    "summer_xgb": {
        "label": "Sommer-XGB",
        "role": "Sommerspecialist · 15. apr.–15. sep.",
        "version": SUMMER_XGB_VERSION,
        "average_mae": 6638.0868,
        "average_wape": 0.144201,
        "average_evaluation": "14 balancerede sommer-folds",
        "latest_holdout_mae": 6638.0868,
        "latest_holdout_wape": 0.144201,
    },
    "tft": {
        "label": "TFT-alternativ",
        "role": "Alternativt forecast",
        "version": TFT_VERSION,
        "average_mae": 4536.2142,
        "average_wape": 0.184640,
        "average_evaluation": "8 tidsserie-folds",
        "latest_holdout_mae": 10025.1712,
        "latest_holdout_wape": 0.205036,
    },
}


def load_future_demand(connection: Any, *, limit: int = HORIZON_DAYS) -> list[DailyDemand]:
    """Create a complete horizon from available weather and known calendar data.

    Open-Meteo can occasionally expose one day less than requested around its
    update boundary. The final date is still safe to forecast: calendar values
    are known ahead and the model pipelines impute missing weather from the
    nearest available forecast day.
    """
    latest_training_date = connection.execute(
        "SELECT MAX(sale_date) FROM training_day_quality"
    ).fetchone()[0]
    rows = connection.execute("""
        WITH bounds AS (
            SELECT MIN(weather_date) AS forecast_start
            FROM features_forecast_daily
            WHERE weather_date > ?
        ),
        forecast_dates AS (
            SELECT CAST(
                bounds.forecast_start + CAST(horizon_step.day AS INTEGER)
                AS DATE
            ) AS weather_date
            FROM bounds, RANGE(?) AS horizon_step(day)
            WHERE bounds.forecast_start IS NOT NULL
        )
        SELECT
            dates.weather_date,
            COALESCE(c.is_public_holiday, FALSE),
            COALESCE(c.is_observance, FALSE),
            COALESCE(c.is_day_off, FALSE),
            COALESCE(c.is_school_holiday, FALSE),
            EXISTS (
                SELECT 1 FROM calendar_daily AS next_calendar
                WHERE next_calendar.event_date = dates.weather_date + INTERVAL 1 DAY
                  AND (next_calendar.is_public_holiday OR next_calendar.is_day_off)
            ),
            EXISTS (
                SELECT 1 FROM calendar_daily AS previous_calendar
                WHERE previous_calendar.event_date = dates.weather_date - INTERVAL 1 DAY
                  AND (previous_calendar.is_public_holiday OR previous_calendar.is_day_off)
            ),
            f.temperature_mean,
            f.temperature_max,
            f.precipitation_sum,
            f.sunshine_hours,
            f.rainy_hours,
            f.wind_speed_mean
        FROM forecast_dates AS dates
        LEFT JOIN features_forecast_daily AS f
            ON f.weather_date = dates.weather_date
        LEFT JOIN calendar_daily AS c
            ON c.event_date = dates.weather_date
        ORDER BY dates.weather_date
    """, [latest_training_date, limit]).fetchall()
    return [DailyDemand(
        demand_date=row[0], net_sales=0.0,
        is_public_holiday=bool(row[1]), is_observance=bool(row[2]),
        is_day_off=bool(row[3]), is_school_holiday=bool(row[4]),
        is_before_public_holiday=bool(row[5]), is_after_public_holiday=bool(row[6]),
        temperature_mean=row[7], temperature_max=row[8], precipitation_sum=row[9],
        sunshine_hours=row[10], rainy_hours=row[11], wind_speed_mean=row[12],
    ) for row in rows]


def _vacation(current: date) -> bool:
    iso_week = current.isocalendar().week
    return (
        iso_week in {7, 42}
        or 27 <= iso_week <= 32
        or (current.month == 12 and current.day >= 20)
        or (current.month == 1 and current.day <= 5)
    )


def _regular_frame(rows: list[DailyDemand], start: date, end: date):
    import pandas as pd

    by_date = {row.demand_date: row for row in rows}
    records = []
    for timestamp in pd.date_range(start, end, freq="D"):
        current = timestamp.date()
        row = by_date.get(current)
        day = (current - date(2020, 1, 1)).days
        records.append({
            "ds": timestamp,
            "y": np.nan if row is None else row.net_sales,
            "weekday_sin": math.sin(2 * math.pi * current.weekday() / 7),
            "weekday_cos": math.cos(2 * math.pi * current.weekday() / 7),
            "annual_sin": math.sin(2 * math.pi * day / 365.25),
            "annual_cos": math.cos(2 * math.pi * day / 365.25),
            "is_public_holiday": float(row.is_public_holiday) if row else 0.0,
            "is_observance": float(row.is_observance) if row else 0.0,
            "is_vacation": float(_vacation(current)),
            "temperature_max": np.nan if row is None else row.temperature_max,
            "precipitation_sum": np.nan if row is None else row.precipitation_sum,
            "sunshine_hours": np.nan if row is None else row.sunshine_hours,
            "wind_speed_mean": np.nan if row is None else row.wind_speed_mean,
        })
    frame = pd.DataFrame(records)
    weather = [
        "temperature_max", "precipitation_sum", "sunshine_hours", "wind_speed_mean"
    ]
    frame[weather] = frame[weather].interpolate(limit_direction="both").fillna(0.0)
    return frame


def _impute_training_target(frame):
    result = frame.copy()
    weekdays = result["ds"].dt.weekday
    medians = result.groupby(weekdays)["y"].transform("median")
    result["y"] = result["y"].fillna(medians).interpolate(limit_direction="both")
    return result


def forecast_tft(train, future, parameters: dict[str, Any] = TFT_PARAMETERS) -> np.ndarray:
    """Fit the frozen tuned TFT profile and return one 15-day point forecast."""
    import lightning.pytorch as pl
    from pytorch_forecasting import TimeSeriesDataSet, TemporalFusionTransformer
    from pytorch_forecasting.data import GroupNormalizer
    from pytorch_forecasting.metrics import MAE

    exogenous = [
        "weekday_sin", "weekday_cos", "annual_sin", "annual_cos",
        "is_public_holiday", "is_observance", "is_vacation",
        "temperature_max", "precipitation_sum", "sunshine_hours", "wind_speed_mean",
    ]
    input_size = int(parameters["input_size"])
    horizon = len(future)
    pl.seed_everything(int(parameters["random_seed"]), workers=True)
    training = train[["ds", "y", *exogenous]].copy()
    training["series"] = "cafe"
    training["time_idx"] = np.arange(len(training))
    dataset = TimeSeriesDataSet(
        training, time_idx="time_idx", target="y", group_ids=["series"],
        max_encoder_length=input_size, max_prediction_length=horizon,
        time_varying_known_reals=["time_idx", *exogenous],
        time_varying_unknown_reals=["y"],
        target_normalizer=GroupNormalizer(groups=["series"]),
    )
    loader = dataset.to_dataloader(train=True, batch_size=32, num_workers=0)
    model = TemporalFusionTransformer.from_dataset(
        dataset, hidden_size=int(parameters["hidden_size"]),
        attention_head_size=int(parameters["attention_head_size"]),
        hidden_continuous_size=int(parameters["hidden_continuous_size"]),
        dropout=float(parameters["dropout"]),
        learning_rate=float(parameters["learning_rate"]),
        loss=MAE(), log_interval=-1, reduce_on_plateau_patience=20,
    )
    trainer = pl.Trainer(
        max_steps=int(parameters["max_steps"]), accelerator="cpu", devices=1,
        logger=False, enable_checkpointing=False, enable_progress_bar=False,
        enable_model_summary=False,
    )
    trainer.fit(model, train_dataloaders=loader)
    prediction_data = __import__("pandas").concat([
        training.iloc[-input_size:],
        future[["ds", *exogenous]].assign(
            y=0.0, series="cafe",
            time_idx=np.arange(len(training), len(training) + horizon),
        ),
    ], ignore_index=True)
    prediction_dataset = TimeSeriesDataSet.from_dataset(
        dataset, prediction_data, predict=True, stop_randomization=True,
    )
    prediction_loader = prediction_dataset.to_dataloader(
        train=False, batch_size=1, num_workers=0,
    )
    prediction = model.predict(prediction_loader, mode="prediction")
    return np.maximum(0.0, np.asarray(prediction[0], dtype=float))


def forecast_signature(connection: Any, model_id: str | None = None) -> str:
    sales_state = connection.execute("""
        SELECT MAX(sale_date), COUNT(*), ROUND(SUM(cleaned_net_sales), 2)
        FROM training_day_quality
    """).fetchone()
    latest_weather = connection.execute(
        "SELECT MAX(forecast_run_at) FROM weather_forecast_daily"
    ).fetchone()[0]
    calendar_state = connection.execute(
        "SELECT COUNT(*), MAX(synced_at) FROM calendar_events"
    ).fetchone()
    business_state = connection.execute(
        "SELECT COUNT(*), MAX(created_at) FROM business_events"
    ).fetchone()
    raw = (
        f"{model_id or MODEL_VERSION}|{sales_state}|{latest_weather}|"
        f"{calendar_state}|{business_state}"
    )
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _event_metadata(connection: Any, dates: list[date]) -> dict[date, dict[str, Any]]:
    if not dates:
        return {}
    rows = connection.execute("""
        SELECT
            d.target_date,
            c.calendar_event_names,
            STRING_AGG(b.name, ', ' ORDER BY b.name) AS business_event_names
        FROM UNNEST(?::DATE[]) AS d(target_date)
        LEFT JOIN calendar_daily AS c ON c.event_date = d.target_date
        LEFT JOIN business_events AS b ON b.event_date = d.target_date
        GROUP BY d.target_date, c.calendar_event_names
    """, [dates]).fetchall()
    return {
        row[0]: {"calendar": row[1], "business": row[2]}
        for row in rows
    }


def generate_forecast_payload(
    connection: Any,
    *,
    tft_forecaster: Callable[[Any, Any, dict[str, Any]], np.ndarray] = forecast_tft,
) -> dict[str, Any]:
    history = load_daily_demand(connection)
    future = load_future_demand(connection)
    if not history:
        raise ValueError("Ingen brugbare træningsdage i databasen")
    if not future:
        raise ValueError("Intet fremtidigt vejrforecast efter seneste salgsdag")

    origin = future[0].demand_date
    # Fit TFT before importing XGBoost's native runtime. Running the neural model
    # second causes severe OpenMP contention on macOS even after XGBoost has fit.
    start = origin - timedelta(days=TRAINING_WINDOW_DAYS)
    train_frame = _impute_training_target(_regular_frame(
        history, start, origin - timedelta(days=1)
    ))
    future_frame = _regular_frame(
        future, origin, future[-1].demand_date
    )
    tft_values = tft_forecaster(train_frame, future_frame, TFT_PARAMETERS)
    if len(tft_values) != len(future):
        raise ValueError("TFT returnerede et forkert antal forecastdage")

    xgb = TrainingWindowModel(XGBDemandModel(
        4, weather=True, prediction_length=len(future), n_jobs=4, **XGB_PARAMETERS,
    ), TRAINING_WINDOW_DAYS)
    xgb.fit(tuple(history), origin)
    xgb_values = xgb.predict(tuple(future))

    return build_forecast_payload(
        connection, future, xgb_values, tft_values,
        model_metadata={
            "model_id": MODEL_VERSION,
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "trained_through": max(row.demand_date for row in history).isoformat(),
            "xgb": MODEL_EVALUATION["xgb"],
            "tft": MODEL_EVALUATION["tft"],
        },
    )


def build_forecast_payload(
    connection: Any,
    future: list[DailyDemand],
    xgb_values: np.ndarray,
    tft_values: np.ndarray,
    *,
    model_metadata: dict[str, Any],
    summer_xgb_values: np.ndarray | None = None,
    explanations: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    if not (len(future) == len(xgb_values) == len(tft_values)):
        raise ValueError("Forecastmodellerne returnerede forskellige antal dage")
    if not future:
        raise ValueError("Forecastet indeholder ingen fremtidige dage")
    if summer_xgb_values is not None and len(summer_xgb_values) != len(future):
        raise ValueError("Sommer-XGBoost returnerede et forkert antal forecastdage")
    origin = future[0].demand_date
    calibration = calibration_for_forecast(connection, before_date=origin)
    event_metadata = _event_metadata(connection, [row.demand_date for row in future])
    weather_run = connection.execute(
        "SELECT MAX(forecast_run_at) FROM weather_forecast_daily"
    ).fetchone()[0]
    generated_at = datetime.now(timezone.utc)
    days = []
    explanations = explanations or {}
    xgb_explanations = explanations.get("xgb", [])
    summer_xgb_explanations = explanations.get("summer_xgb", [])
    tft_explanations = explanations.get("tft", [])
    for index, (row, xgb_value, tft_value) in enumerate(
        zip(future, xgb_values, tft_values, strict=True)
    ):
        events = event_metadata.get(row.demand_date, {})
        summer_value = (
            float(summer_xgb_values[index])
            if summer_xgb_values is not None and is_summer_date(row.demand_date)
            else None
        )
        horizon = (row.demand_date - origin).days + 1
        intervals = {
            "xgb": prediction_interval(
                float(xgb_value), model="xgb", horizon=horizon,
                calibration=calibration,
            ),
            "summer_xgb": (
                prediction_interval(
                    summer_value, model="summer_xgb", horizon=horizon,
                    calibration=calibration,
                ) if summer_value is not None else None
            ),
            "tft": prediction_interval(
                float(tft_value), model="tft", horizon=horizon,
                calibration=calibration,
            ),
        }
        days.append({
            "date": row.demand_date.isoformat(),
            "horizon": horizon,
            "xgb": round(float(xgb_value), 2),
            "summer_xgb": round(summer_value, 2) if summer_value is not None else None,
            "tft": round(float(tft_value), 2),
            "difference": round(float(tft_value - xgb_value), 2),
            "temperature_max": row.temperature_max,
            "precipitation_sum": row.precipitation_sum,
            "sunshine_hours": row.sunshine_hours,
            "is_public_holiday": row.is_public_holiday,
            "is_observance": row.is_observance,
            "is_vacation": _vacation(row.demand_date),
            "calendar_events": events.get("calendar"),
            "business_events": events.get("business"),
            "explanations": {
                "xgb": xgb_explanations[index] if index < len(xgb_explanations) else None,
                "summer_xgb": (
                    summer_xgb_explanations[index]
                    if index < len(summer_xgb_explanations) else None
                ),
                "tft": tft_explanations[index] if index < len(tft_explanations) else None,
            },
            "prediction_intervals": intervals,
        })
    return {
        "signature": forecast_signature(connection, model_metadata["model_id"]),
        "model_version": model_metadata["model_id"],
        "model_trained_at": model_metadata["trained_at"],
        "generated_at": generated_at.isoformat(),
        "weather_run_at": weather_run.isoformat() if weather_run else None,
        "training_through": model_metadata["trained_through"],
        "forecast_from": future[0].demand_date.isoformat(),
        "forecast_through": future[-1].demand_date.isoformat(),
        "training_window_days": TRAINING_WINDOW_DAYS,
        "weather_source": "Open-Meteo forecast",
        "prediction_interval_method": {
            "name": "Rolling split conformal",
            "target_coverage": 0.95,
            "minimum_completed_errors": 19,
            "calibration": calibration,
        },
        "models": {
            "xgb": {**model_metadata.get("xgb", {}), **MODEL_EVALUATION["xgb"]},
            "summer_xgb": {
                **model_metadata.get("summer_xgb", {}),
                **MODEL_EVALUATION["summer_xgb"],
            },
            "tft": {**model_metadata.get("tft", {}), **MODEL_EVALUATION["tft"]},
        },
        "days": days,
    }


def load_cached_forecast(path: Path, signature: str) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if payload.get("signature") == signature else None


def write_forecast(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
