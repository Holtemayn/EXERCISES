from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from cafecaster.config import EnrichmentSettings
from cafecaster.model_registry import train_model_registry
from cafecaster.storage import Warehouse


def main() -> None:
    parser = argparse.ArgumentParser(description="Træn og gem XGBoost og TFT")
    parser.add_argument("--model-dir", type=Path)
    args = parser.parse_args()
    settings = EnrichmentSettings.from_env()
    model_dir = args.model_dir or Path(os.getenv(
        "CAFECASTER_MODEL_DIR", settings.db_path.parent / "models"
    ))
    with Warehouse(settings.db_path) as warehouse:
        metadata = train_model_registry(warehouse.connection, model_dir)
    print(json.dumps(metadata, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
