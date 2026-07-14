from datetime import date, datetime, timezone
import json

import pytest

import numpy as np

from cafecaster.model_registry import (
    _feature_label,
    _group_xgb_contributions,
    _xgb_summary,
    load_current_model,
    model_needs_retraining,
)
from cafecaster.operations import exclusive_pipeline_lock, runtime_paths


def write_registry(path, trained_at: str) -> None:
    model = path / "model-1"
    model.mkdir(parents=True)
    (model / "metadata.json").write_text(json.dumps({
        "model_id": "model-1",
        "model_directory": "model-1",
        "trained_at": trained_at,
    }), encoding="utf-8")
    (path / "current.json").write_text(json.dumps({
        "model_directory": "model-1"
    }), encoding="utf-8")


def test_registry_retrains_once_per_calendar_month(tmp_path) -> None:
    assert model_needs_retraining(tmp_path, as_of=date(2026, 7, 1))
    write_registry(tmp_path, "2026-07-13T04:15:00+00:00")
    assert not model_needs_retraining(tmp_path, as_of=date(2026, 7, 31))
    assert model_needs_retraining(tmp_path, as_of=date(2026, 8, 1))
    assert model_needs_retraining(tmp_path, as_of=date(2026, 7, 14), force=True)
    assert load_current_model(tmp_path)["model_id"] == "model-1"


def test_runtime_paths_follow_database_volume(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("CAFECASTER_MODEL_DIR", raising=False)
    monkeypatch.delenv("CAFECASTER_FORECAST_PATH", raising=False)
    models, forecast = runtime_paths(tmp_path / "cafecaster.duckdb")
    assert models == tmp_path / "models"
    assert forecast == tmp_path / "forecast" / "latest.json"


def test_pipeline_lock_rejects_overlap(tmp_path) -> None:
    database = tmp_path / "cafecaster.duckdb"
    with exclusive_pipeline_lock(database):
        with pytest.raises(RuntimeError, match="allerede"):
            with exclusive_pipeline_lock(database):
                pass


def test_xgb_shap_features_are_grouped_into_readable_reasons() -> None:
    contributions = _group_xgb_contributions(
        ["sunshine_hours", "weekday_2", "annual_sin_1", "annual_cos_1"],
        np.asarray([1200.0, 800.0, -250.0, -150.0]),
        np.asarray([10.0, 1.0, 0.4, -0.9]),
    )

    assert [item["feature"] for item in contributions] == [
        "sol", "onsdagseffekt", "sæson",
    ]
    assert contributions[-1]["contribution"] == -400.0
    assert _xgb_summary(contributions) == (
        "Højere forecast især på grund af sol, onsdagseffekt. "
        "Trækkes ned af sæson."
    )
    assert _feature_label("weekday_trend_ratio_4v4") == "ugedagens salgstrend"
