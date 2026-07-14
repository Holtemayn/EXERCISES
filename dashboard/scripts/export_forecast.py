from __future__ import annotations

import json
import os
from pathlib import Path
import sys

import duckdb


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from cafecaster.forecast_evaluation import load_forecast_evaluation

DB_PATH = Path(os.getenv(
    "CAFECASTER_DB_PATH", ROOT / "data" / "cafecaster.duckdb"
))
CACHE_PATH = Path(os.getenv(
    "CAFECASTER_FORECAST_PATH",
    ROOT / "artifacts" / "forecasting" / "latest-production-forecast.json",
))
if not CACHE_PATH.exists():
    raise FileNotFoundError(
        f"Forecast mangler: kør scripts/generate_forecast.py ({CACHE_PATH})"
    )
payload = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
if DB_PATH.exists():
    with duckdb.connect(str(DB_PATH), read_only=True) as connection:
        payload["history"] = load_forecast_evaluation(connection)
else:
    payload["history"] = {
        "days": [], "metrics": {}, "stored_forecasts": 0,
        "horizons": [1, 3, 10],
    }

json.dump(payload, sys.stdout, ensure_ascii=False, separators=(",", ":"))
