from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
from typing import Any
import uuid

import numpy as np

from .daypart_forecast import predict_dayparts, train_daypart_model
from .forecasting import XGBDemandModel, load_daily_demand
from .production_forecast import (
    HORIZON_DAYS,
    MODEL_EVALUATION,
    MODEL_VERSION,
    TFT_PARAMETERS,
    TRAINING_WINDOW_DAYS,
    XGB_PARAMETERS,
    _impute_training_target,
    _regular_frame,
    load_future_demand,
)


CURRENT_MODEL_FILE = "current.json"
TFT_EXOGENOUS = [
    "weekday_sin", "weekday_cos", "annual_sin", "annual_cos",
    "is_public_holiday", "is_observance", "is_vacation",
    "temperature_max", "precipitation_sum", "sunshine_hours", "wind_speed_mean",
]


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f"{path.suffix}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    os.replace(temporary, path)


def load_current_model(registry: Path) -> dict[str, Any] | None:
    pointer = registry / CURRENT_MODEL_FILE
    if not pointer.exists():
        return None
    try:
        current = json.loads(pointer.read_text(encoding="utf-8"))
        metadata_path = registry / current["model_directory"] / "metadata.json"
        return json.loads(metadata_path.read_text(encoding="utf-8"))
    except (KeyError, OSError, json.JSONDecodeError):
        return None


def model_needs_retraining(
    registry: Path, *, as_of: date, force: bool = False
) -> bool:
    if force:
        return True
    current = load_current_model(registry)
    if current is None:
        return True
    trained_at = datetime.fromisoformat(current["trained_at"]).date()
    return (trained_at.year, trained_at.month) != (as_of.year, as_of.month)


def _tft_training_data(history, training_start: date, origin: date):
    train = _impute_training_target(_regular_frame(
        history, training_start, origin - timedelta(days=1)
    ))
    training = train[["ds", "y", *TFT_EXOGENOUS]].copy()
    training["series"] = "cafe"
    training["time_idx"] = (
        training["ds"].dt.date.map(lambda value: (value - training_start).days)
    )
    return training


def _train_tft(history, training_start: date, origin: date, directory: Path) -> None:
    import lightning.pytorch as pl
    import torch
    from pytorch_forecasting import TimeSeriesDataSet, TemporalFusionTransformer
    from pytorch_forecasting.data import GroupNormalizer
    from pytorch_forecasting.metrics import MAE

    training = _tft_training_data(history, training_start, origin)
    pl.seed_everything(int(TFT_PARAMETERS["random_seed"]), workers=True)
    dataset = TimeSeriesDataSet(
        training, time_idx="time_idx", target="y", group_ids=["series"],
        max_encoder_length=int(TFT_PARAMETERS["input_size"]),
        max_prediction_length=HORIZON_DAYS,
        time_varying_known_reals=["time_idx", *TFT_EXOGENOUS],
        time_varying_unknown_reals=["y"],
        target_normalizer=GroupNormalizer(groups=["series"]),
    )
    loader = dataset.to_dataloader(train=True, batch_size=32, num_workers=0)
    model = TemporalFusionTransformer.from_dataset(
        dataset, hidden_size=int(TFT_PARAMETERS["hidden_size"]),
        attention_head_size=int(TFT_PARAMETERS["attention_head_size"]),
        hidden_continuous_size=int(TFT_PARAMETERS["hidden_continuous_size"]),
        dropout=float(TFT_PARAMETERS["dropout"]),
        learning_rate=float(TFT_PARAMETERS["learning_rate"]),
        loss=MAE(), log_interval=-1, reduce_on_plateau_patience=20,
    )
    trainer = pl.Trainer(
        max_steps=int(TFT_PARAMETERS["max_steps"]), accelerator="cpu", devices=1,
        logger=False, enable_checkpointing=False, enable_progress_bar=False,
        enable_model_summary=False,
    )
    trainer.fit(model, train_dataloaders=loader)
    trainer.save_checkpoint(directory / "tft.ckpt")
    torch.save(dataset.get_parameters(), directory / "tft-dataset.pt")


def _train_xgb(history, training_start: date, origin: date, directory: Path) -> None:
    selected = tuple(
        row for row in history if training_start <= row.demand_date < origin
    )
    model = XGBDemandModel(
        4, weather=True, prediction_length=HORIZON_DAYS, n_jobs=4,
        **XGB_PARAMETERS,
    )
    model.fit(selected, origin)
    model.model.save_model(directory / "xgb.ubj")


def train_model_registry(
    connection: Any,
    registry: Path,
    *,
    trained_at: datetime | None = None,
) -> dict[str, Any]:
    history = load_daily_demand(connection)
    if len(history) < TRAINING_WINDOW_DAYS // 2:
        raise ValueError("Ikke nok brugbare salgsdage til modeltræning")
    trained_at = trained_at or datetime.now(timezone.utc)
    origin = max(row.demand_date for row in history) + timedelta(days=1)
    training_start = origin - timedelta(days=TRAINING_WINDOW_DAYS)
    model_id = f"{trained_at:%Y%m%dT%H%M%SZ}-{MODEL_VERSION}-{uuid.uuid4().hex[:8]}"
    final_directory = registry / model_id
    temporary_directory = registry / f".{model_id}-{uuid.uuid4().hex}.tmp"
    registry.mkdir(parents=True, exist_ok=True)
    temporary_directory.mkdir(parents=True)
    try:
        # TFT must initialize before XGBoost's native runtime on macOS.
        _train_tft(history, training_start, origin, temporary_directory)
        _train_xgb(history, training_start, origin, temporary_directory)
        daypart = train_daypart_model(
            connection, training_start, origin, temporary_directory / "daypart-xgb.ubj"
        )
        metadata = {
            "model_id": model_id,
            "model_directory": model_id,
            "model_version": MODEL_VERSION,
            "trained_at": trained_at.isoformat(),
            "trained_through": (origin - timedelta(days=1)).isoformat(),
            "training_start": training_start.isoformat(),
            "training_window_days": TRAINING_WINDOW_DAYS,
            "horizon_days": HORIZON_DAYS,
            "xgb": {"parameters": XGB_PARAMETERS, **MODEL_EVALUATION["xgb"]},
            "tft": {"parameters": TFT_PARAMETERS, **MODEL_EVALUATION["tft"]},
            "daypart_xgb": daypart,
        }
        _write_json_atomic(temporary_directory / "metadata.json", metadata)
        os.replace(temporary_directory, final_directory)
        _write_json_atomic(registry / CURRENT_MODEL_FILE, {
            "model_directory": model_id,
            "activated_at": datetime.now(timezone.utc).isoformat(),
        })
        return metadata
    except Exception:
        shutil.rmtree(temporary_directory, ignore_errors=True)
        raise


def _predict_tft(history, future, metadata: dict[str, Any], directory: Path) -> np.ndarray:
    import pandas as pd
    import torch
    from pytorch_forecasting import TimeSeriesDataSet, TemporalFusionTransformer

    training_start = date.fromisoformat(metadata["training_start"])
    origin = future[0].demand_date
    training = _tft_training_data(history, training_start, origin)
    future_frame = _regular_frame(future, origin, future[-1].demand_date)
    future_values = future_frame[["ds", *TFT_EXOGENOUS]].assign(
        y=0.0,
        series="cafe",
        time_idx=lambda frame: frame["ds"].dt.date.map(
            lambda value: (value - training_start).days
        ),
    )
    input_size = int(metadata["tft"]["parameters"]["input_size"])
    prediction_data = pd.concat([
        training.iloc[-input_size:], future_values
    ], ignore_index=True)
    parameters = torch.load(
        directory / "tft-dataset.pt", map_location="cpu", weights_only=False
    )
    prediction_dataset = TimeSeriesDataSet.from_parameters(
        parameters, prediction_data, predict=True, stop_randomization=True,
    )
    loader = prediction_dataset.to_dataloader(
        train=False, batch_size=1, num_workers=0
    )
    model = TemporalFusionTransformer.load_from_checkpoint(
        directory / "tft.ckpt", map_location="cpu"
    )
    prediction = model.predict(loader, mode="prediction")
    return np.maximum(0.0, np.asarray(prediction[0], dtype=float))


def _predict_xgb(history, future, metadata: dict[str, Any], directory: Path) -> np.ndarray:
    training_start = date.fromisoformat(metadata["training_start"])
    model = XGBDemandModel(
        4, weather=True, prediction_length=HORIZON_DAYS, n_jobs=4,
        **metadata["xgb"]["parameters"],
    )
    selected = tuple(row for row in history if row.demand_date >= training_start)
    model.features.fit(selected)
    model.features.start_date = training_start
    model.origin = future[0].demand_date
    model.model.load_model(directory / "xgb.ubj")
    return model.predict(tuple(future))


def predict_from_registry(
    connection: Any, registry: Path
) -> tuple[list, np.ndarray, np.ndarray, dict[str, Any]]:
    metadata = load_current_model(registry)
    if metadata is None:
        raise FileNotFoundError("Ingen aktiv model i modelregistret")
    history = load_daily_demand(connection)
    future = load_future_demand(connection)
    if len(future) != HORIZON_DAYS:
        raise ValueError(
            f"Forventede {HORIZON_DAYS} forecastdage, men fandt {len(future)}"
        )
    directory = registry / metadata["model_directory"]
    # Keep native runtimes ordered consistently with training.
    tft_values = _predict_tft(history, future, metadata, directory)
    xgb_values = _predict_xgb(history, future, metadata, directory)
    return future, xgb_values, tft_values, metadata


def predict_dayparts_from_registry(
    connection: Any,
    registry: Path,
    future: list,
    daily_xgb: np.ndarray,
    metadata: dict[str, Any],
) -> list[dict[str, Any]]:
    directory = registry / metadata["model_directory"]
    return predict_dayparts(
        connection,
        date.fromisoformat(metadata["training_start"]),
        future[0].demand_date,
        [row.demand_date for row in future],
        daily_xgb,
        directory / "daypart-xgb.ubj",
    )
