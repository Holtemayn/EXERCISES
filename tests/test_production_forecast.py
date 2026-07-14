from datetime import date
import json

from cafecaster.production_forecast import (
    MODEL_EVALUATION,
    TFT_PARAMETERS,
    XGB_PARAMETERS,
    _vacation,
    load_cached_forecast,
    write_forecast,
)


def test_production_profiles_use_selected_tuning_parameters() -> None:
    assert XGB_PARAMETERS["n_estimators"] == 1800
    assert XGB_PARAMETERS["reg_lambda"] == 100.0
    assert TFT_PARAMETERS["input_size"] == 168
    assert TFT_PARAMETERS["max_steps"] == 500
    assert MODEL_EVALUATION["xgb"]["role"] == "Produktionskandidat"
    assert MODEL_EVALUATION["tft"]["role"] == "Challenger"


def test_vacation_feature_covers_summer_and_autumn() -> None:
    assert _vacation(date(2026, 7, 13))
    assert _vacation(date(2026, 10, 12))
    assert not _vacation(date(2026, 9, 14))


def test_forecast_cache_requires_matching_signature(tmp_path) -> None:
    path = tmp_path / "forecast.json"
    write_forecast(path, {"signature": "current", "days": []})
    assert load_cached_forecast(path, "current") == {
        "signature": "current", "days": []
    }
    assert load_cached_forecast(path, "stale") is None
    assert json.loads(path.read_text(encoding="utf-8"))["signature"] == "current"
