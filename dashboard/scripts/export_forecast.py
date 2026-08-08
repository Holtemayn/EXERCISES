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
        forecast_dates = [row["date"] for row in payload.get("days", [])]
        if forecast_dates:
            placeholders = ",".join("?" for _ in forecast_dates)
            rows = connection.execute(f"""
                SELECT target_date, daypart, predicted_net_sales
                FROM demand_forecast_dayparts
                WHERE target_date IN ({placeholders})
                QUALIFY ROW_NUMBER() OVER (
                    PARTITION BY target_date, daypart
                    ORDER BY created_at DESC, forecast_batch_id DESC
                ) = 1
                ORDER BY target_date, CASE daypart
                    WHEN 'morning' THEN 1 WHEN 'lunch' THEN 2
                    WHEN 'afternoon' THEN 3 WHEN 'evening' THEN 4 END
            """, forecast_dates).fetchall()
            if rows:
                payload["dayparts"] = [{
                    "date": row[0].isoformat(),
                    "daypart": row[1],
                    "predicted_net_sales": round(float(row[2]), 2),
                } for row in rows]
        target_row = connection.execute("""
            SELECT revenue_per_staff_hour_target
            FROM staffing_rules WHERE is_active
            ORDER BY updated_at DESC LIMIT 1
        """).fetchone()
        rule_rows = connection.execute("""
            SELECT daypart, duration_hours, minimum_average_headcount
            FROM staffing_daypart_rules WHERE is_active
        """).fetchall()
        planned_rows = connection.execute(f"""
            SELECT shift_date, SUM(planned_staff_hours)
            FROM planday_shift_dayparts
            WHERE shift_date IN ({placeholders})
            GROUP BY shift_date
        """, forecast_dates).fetchall() if forecast_dates else []
        planned_by_date = {date: 0.0 for date in forecast_dates}
        planned_by_date.update({
            row[0].isoformat(): round(float(row[1]), 2)
            for row in planned_rows
        })
        payload["staffing"] = {
            "target": float(target_row[0]) if target_row else 800.0,
            "rules": {row[0]: {
                "duration_hours": float(row[1]),
                "minimum_average_headcount": float(row[2]),
            } for row in rule_rows},
            "planday_hours": planned_by_date,
        }
else:
    payload["history"] = {
        "days": [], "metrics": {}, "stored_forecasts": 0,
        "horizons": [1, 3, 10],
        "model_days": [], "model_metrics": {},
        "models": ["xgb", "summer_xgb", "tft"],
    }
    payload["staffing"] = {
        "target": 800.0,
        "rules": {},
        "planday_hours": {},
    }

json.dump(payload, sys.stdout, ensure_ascii=False, separators=(",", ":"))
