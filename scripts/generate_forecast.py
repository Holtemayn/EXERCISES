from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from cafecaster.config import EnrichmentSettings
from cafecaster.model_registry import (
    load_current_model,
    predict_dayparts_from_registry,
    predict_from_registry,
    train_model_registry,
)
from cafecaster.production_forecast import (
    build_forecast_payload,
    forecast_signature,
    load_cached_forecast,
    write_forecast,
)
from cafecaster.storage import Warehouse


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Kør inference med gemte XGBoost- og TFT-modeller"
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--force", action="store_true", help="Ignorér forecastcache")
    parser.add_argument(
        "--retrain", action="store_true", help="Træn og aktivér begge modeller først"
    )
    parser.add_argument("--stdout", action="store_true")
    args = parser.parse_args()

    settings = EnrichmentSettings.from_env()
    model_dir = args.model_dir or Path(os.getenv(
        "CAFECASTER_MODEL_DIR", settings.db_path.parent / "models"
    ))
    output = args.output or Path(os.getenv(
        "CAFECASTER_FORECAST_PATH",
        settings.db_path.parent / "forecast" / "latest.json",
    ))
    with Warehouse(settings.db_path) as warehouse:
        if args.retrain:
            metadata = train_model_registry(warehouse.connection, model_dir)
        else:
            metadata = load_current_model(model_dir)
        if metadata is None:
            raise RuntimeError(
                "Modelregistret mangler en aktiv model; træn lokalt med "
                "scripts/train_models.py"
            )
        signature = forecast_signature(warehouse.connection, metadata["model_id"])
        payload = None if args.force else load_cached_forecast(output, signature)
        if payload is None:
            (
                future, xgb_values, summer_xgb_values, tft_values,
                metadata, explanations,
            ) = predict_from_registry(warehouse.connection, model_dir)
            dayparts = predict_dayparts_from_registry(
                warehouse.connection, model_dir, future, xgb_values, metadata
            )
            payload = build_forecast_payload(
                warehouse.connection, future, xgb_values, tft_values,
                model_metadata=metadata,
                summer_xgb_values=summer_xgb_values,
                explanations=explanations,
            )
            payload["dayparts"] = dayparts
            write_forecast(output, payload)
    if args.stdout:
        print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    else:
        print(
            f"Forecast {payload['forecast_from']}–{payload['forecast_through']} "
            f"med {payload['model_version']} skrevet til {output}"
        )


if __name__ == "__main__":
    main()
