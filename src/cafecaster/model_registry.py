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
from .summer_forecast import SummerXGBDemandModel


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


def _train_summer_xgb(history, origin: date, directory: Path) -> dict[str, Any]:
    selected = tuple(row for row in history if row.demand_date < origin)
    model = SummerXGBDemandModel(
        prediction_length=HORIZON_DAYS, n_jobs=4, **XGB_PARAMETERS,
    )
    model.fit(selected, origin)
    model.model.save_model(directory / "summer-xgb.ubj")
    return {
        "parameters": XGB_PARAMETERS,
        **MODEL_EVALUATION["summer_xgb"],
        "training_start": min(row.demand_date for row in selected).isoformat(),
        "summer_training_days": model.summer_training_days,
        "season_start": "04-15",
        "season_end": "09-15",
    }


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
        summer_xgb = _train_summer_xgb(history, origin, temporary_directory)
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
            "summer_xgb": summer_xgb,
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


def attach_summer_model(connection: Any, registry: Path) -> dict[str, Any]:
    """Train the summer specialist locally and add it to the active bundle."""
    metadata = load_current_model(registry)
    if metadata is None:
        raise FileNotFoundError("Ingen aktiv model i modelregistret")
    history = load_daily_demand(connection)
    if not history:
        raise ValueError("Ingen træningsdata til Sommer-XGB")
    origin = max(row.demand_date for row in history) + timedelta(days=1)
    directory = registry / metadata["model_directory"]
    summer_metadata = _train_summer_xgb(history, origin, directory)
    metadata["summer_xgb"] = summer_metadata
    metadata["model_version"] = MODEL_VERSION
    metadata["model_id"] = metadata["model_id"].replace(
        "daily-dual-v1", MODEL_VERSION
    )
    _write_json_atomic(directory / "metadata.json", metadata)
    return metadata


def _feature_label(name: str) -> str:
    labels = {
        "trend_days": "langsigtet trend",
        "recent_trend_ratio": "seneste salgstrend",
        "weekday_trend_ratio_4v4": "ugedagens salgstrend",
        "recent_median_28": "seneste 28 dages salg",
        "temperature_mean": "temperatur",
        "temperature_max": "temperatur",
        "precipitation_sum": "regn",
        "sunshine_hours": "sol",
        "rainy_hours": "regntimer",
        "wind_speed_mean": "vind",
        "is_public_holiday": "helligdag",
        "is_observance": "mærkedag",
        "is_before_public_holiday": "dagen før helligdag",
        "is_after_public_holiday": "dagen efter helligdag",
        "is_winter_vacation": "vinterferie",
        "is_easter_vacation": "påskeferie",
        "is_summer_vacation": "sommerferie",
        "is_autumn_vacation": "efterårsferie",
        "is_christmas_vacation": "juleferie",
        "is_vacation": "ferieperiode",
        "time_idx": "langsigtet trend",
        "year": "årlig vækst",
        "iso_week": "ugenummer",
        "summer_day": "placering i sommersæsonen",
        "annual_sin": "sæson",
        "annual_cos": "sæson",
        "weekday_sin": "ugedag",
        "weekday_cos": "ugedag",
        "y": "historisk salg",
    }
    if name in labels:
        return labels[name]
    if name.startswith("weekday_") and name.removeprefix("weekday_").isdigit():
        weekdays = (
            "mandagseffekt", "tirsdagseffekt", "onsdagseffekt",
            "torsdagseffekt", "fredagseffekt", "lørdagseffekt", "søndagseffekt",
        )
        return weekdays[int(name.removeprefix("weekday_"))]
    if name.startswith("annual_"):
        return "sæson"
    if name.startswith("lag_") or name.startswith("weekday_median_") or name.startswith("weekday_mean_"):
        return "historisk salg for ugedagen"
    return name.replace("_", " ")


def _group_xgb_contributions(
    names: list[str], values: np.ndarray, feature_values: np.ndarray
) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for name, contribution, feature_value in zip(
        names, values, feature_values, strict=True
    ):
        label = _feature_label(name)
        item = grouped.setdefault(label, {
            "feature": label, "contribution": 0.0, "source_features": [],
        })
        item["contribution"] += float(contribution)
        item["source_features"].append({
            "name": name,
            "value": None if np.isnan(feature_value) else round(float(feature_value), 4),
        })
    ordered = sorted(
        grouped.values(), key=lambda item: abs(item["contribution"]), reverse=True
    )
    for item in ordered:
        item["contribution"] = round(item["contribution"], 2)
        item["direction"] = "up" if item["contribution"] >= 0 else "down"
    return ordered


def _xgb_summary(contributions: list[dict[str, Any]]) -> str:
    positive = [
        item["feature"] for item in contributions
        if item["contribution"] > 0
    ][:3]
    negative = [
        item["feature"] for item in contributions
        if item["contribution"] < 0
    ][:2]
    if positive:
        summary = f"Højere forecast især på grund af {', '.join(positive)}."
    elif negative:
        summary = f"Lavere forecast især på grund af {', '.join(negative)}."
    else:
        summary = "Ingen enkelt feature flytter forecastet markant fra modellens basisniveau."
    if positive and negative:
        summary += f" Trækkes ned af {', '.join(negative)}."
    return summary


def _predict_tft(
    history, future, metadata: dict[str, Any], directory: Path
) -> tuple[np.ndarray, list[dict[str, Any]]]:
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
    raw = model.predict(loader, mode="raw")
    prediction = model.to_prediction(raw)
    values = np.maximum(0.0, np.asarray(prediction[0], dtype=float))

    explanations: list[dict[str, Any]] = []
    try:
        decoder_weights = np.asarray(raw["decoder_variables"][0, :, 0, :], dtype=float)
        decoder_names = list(model.decoder_variables)
        encoder_attention = np.asarray(raw["encoder_attention"][0], dtype=float)
        encoder_dates = [value.date().isoformat() for value in training["ds"].iloc[-input_size:]]
        for index, weights in enumerate(decoder_weights[:len(future)]):
            grouped_variables: dict[str, dict[str, Any]] = {}
            for name, weight in zip(decoder_names, weights, strict=True):
                label = _feature_label(name)
                item = grouped_variables.setdefault(label, {
                    "label": label, "weight": 0.0, "source_features": [],
                })
                item["weight"] += float(weight)
                item["source_features"].append(name)
            variables = sorted(grouped_variables.values(),
                key=lambda item: item["weight"], reverse=True,
            )
            for item in variables:
                item["weight"] = round(item["weight"], 6)
            attention = np.nanmean(encoder_attention[index], axis=0)
            attention = np.nan_to_num(attention, nan=0.0)
            if attention.sum() > 0:
                attention = attention / attention.sum()
            dates = encoder_dates[-len(attention):]
            top_attention = sorted(({
                "date": value_date, "weight": round(float(weight), 6),
            } for value_date, weight in zip(dates, attention, strict=True)),
                key=lambda item: item["weight"], reverse=True,
            )[:5]
            top_labels = []
            for item in variables:
                if item["label"] not in top_labels:
                    top_labels.append(item["label"])
                if len(top_labels) == 3:
                    break
            explanations.append({
                "available": True,
                "method": "TFT variable selection og temporal attention",
                "summary": f"TFT lægger mest vægt på {', '.join(top_labels)}.",
                "variable_selection": variables,
                "attention": top_attention,
            })
    except (AttributeError, IndexError, KeyError, TypeError, ValueError):
        explanations = [{
            "available": False,
            "method": "TFT variable selection og temporal attention",
            "summary": "TFT-forklaring kunne ikke udtrækkes for denne kørsel.",
            "variable_selection": [], "attention": [],
        } for _ in future]
    return values, explanations


def _predict_xgb(
    history, future, metadata: dict[str, Any], directory: Path
) -> tuple[np.ndarray, list[dict[str, Any]]]:
    import xgboost as xgb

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
    rows = tuple(future)
    values = model.predict(rows)
    origins = tuple(model.origin for _ in rows)
    matrix = model.features.transform(rows, origins)
    names = model.features.feature_names()
    contributions = model.model.get_booster().predict(
        xgb.DMatrix(matrix), pred_contribs=True,
    )
    explanations = []
    for feature_values, shap_values in zip(matrix, contributions, strict=True):
        grouped = _group_xgb_contributions(names, shap_values[:-1], feature_values)
        explanations.append({
            "available": True,
            "method": "TreeSHAP",
            "baseline": round(float(shap_values[-1]), 2),
            "summary": _xgb_summary(grouped),
            "contributions": grouped,
        })
    return values, explanations


def _predict_summer_xgb(
    history, future, metadata: dict[str, Any], directory: Path
) -> tuple[np.ndarray, list[dict[str, Any]]]:
    import xgboost as xgb

    summer_metadata = metadata.get("summer_xgb")
    if not summer_metadata:
        raise FileNotFoundError("Det aktive modelbundle mangler Sommer-XGB-metadata")
    training_start = date.fromisoformat(summer_metadata["training_start"])
    model = SummerXGBDemandModel(
        prediction_length=HORIZON_DAYS, n_jobs=4,
        **summer_metadata["parameters"],
    )
    selected = tuple(
        row for row in history
        if training_start <= row.demand_date < future[0].demand_date
    )
    model.features.fit(selected)
    model.features.start_date = training_start
    model.origin = future[0].demand_date
    model.model.load_model(directory / "summer-xgb.ubj")
    rows = tuple(future)
    values = model.predict(rows)
    origins = tuple(model.origin for _ in rows)
    matrix = model.features.transform(rows, origins)
    names = model.features.feature_names()
    contributions = model.model.get_booster().predict(
        xgb.DMatrix(matrix), pred_contribs=True,
    )
    explanations = []
    for feature_values, shap_values in zip(matrix, contributions, strict=True):
        grouped = _group_xgb_contributions(names, shap_values[:-1], feature_values)
        explanations.append({
            "available": True,
            "method": "TreeSHAP",
            "baseline": round(float(shap_values[-1]), 2),
            "summary": _xgb_summary(grouped),
            "contributions": grouped,
        })
    return values, explanations


def predict_from_registry(
    connection: Any, registry: Path
) -> tuple[
    list, np.ndarray, np.ndarray, np.ndarray, dict[str, Any],
    dict[str, list[dict[str, Any]]],
]:
    metadata = load_current_model(registry)
    if metadata is None:
        raise FileNotFoundError("Ingen aktiv model i modelregistret")
    history = load_daily_demand(connection)
    model_horizon = max(
        HORIZON_DAYS, int(metadata.get("horizon_days", HORIZON_DAYS))
    )
    future = load_future_demand(connection, limit=model_horizon)
    if len(future) != model_horizon:
        raise ValueError(
            f"Forventede {model_horizon} modeldage, men fandt {len(future)}"
        )
    directory = registry / metadata["model_directory"]
    # Keep native runtimes ordered consistently with training.
    tft_values, tft_explanations = _predict_tft(history, future, metadata, directory)
    xgb_values, xgb_explanations = _predict_xgb(history, future, metadata, directory)
    summer_xgb_values, summer_xgb_explanations = _predict_summer_xgb(
        history, future, metadata, directory
    )
    public_slice = slice(0, HORIZON_DAYS)
    return (
        future[public_slice], xgb_values[public_slice],
        summer_xgb_values[public_slice], tft_values[public_slice], metadata,
        {
            "xgb": xgb_explanations[public_slice],
            "summer_xgb": summer_xgb_explanations[public_slice],
            "tft": tft_explanations[public_slice],
        },
    )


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
