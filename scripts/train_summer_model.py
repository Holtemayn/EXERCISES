from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from cafecaster.config import EnrichmentSettings
from cafecaster.model_registry import attach_summer_model
from cafecaster.storage import Warehouse


def main() -> None:
    if any(os.getenv(name) for name in (
        "RAILWAY_PROJECT_ID", "RAILWAY_ENVIRONMENT_ID", "RAILWAY_SERVICE_ID",
    )):
        raise RuntimeError("Sommer-XGB må kun trænes lokalt, aldrig i Railway")
    parser = argparse.ArgumentParser(
        description="Træn Sommer-XGB lokalt og føj den til det aktive modelbundle"
    )
    parser.add_argument("--model-dir", type=Path)
    args = parser.parse_args()
    settings = EnrichmentSettings.from_env()
    model_dir = args.model_dir or Path(os.getenv(
        "CAFECASTER_MODEL_DIR", settings.db_path.parent / "models"
    ))
    with Warehouse(settings.db_path) as warehouse:
        metadata = attach_summer_model(warehouse.connection, model_dir)
    print(json.dumps(metadata["summer_xgb"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
