from datetime import date, datetime, timezone
import json

import pytest

from cafecaster.model_registry import load_current_model, model_needs_retraining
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
