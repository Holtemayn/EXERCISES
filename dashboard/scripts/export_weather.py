from __future__ import annotations

import json
import os
from pathlib import Path
import sys

import duckdb


ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.getenv("CAFECASTER_DB_PATH", ROOT / "data" / "cafecaster.duckdb"))


def number(value):
    return None if value is None else round(float(value), 2)


connection = duckdb.connect(str(DB_PATH), read_only=True)
rows = connection.execute(
    """
    SELECT
        weather_date,
        weather_hour,
        temperature_2m,
        precipitation,
        sunshine_duration,
        cloud_cover,
        wind_speed_10m,
        wind_gusts_10m,
        weather_type,
        is_thunder
    FROM weather_observed_hourly
    WHERE weather_hour >= 8 AND weather_hour < 22
    ORDER BY weather_date, weather_hour
    """
).fetchall()

json.dump(
    {
        "source": "Open-Meteo Historical Weather API",
        "rows": [
            [
                row[0].isoformat(),
                int(row[1]),
                number(row[2]),
                number(row[3]),
                number(row[4]),
                number(row[5]),
                number(row[6]),
                number(row[7]),
                row[8],
                bool(row[9]),
            ]
            for row in rows
        ],
    },
    sys.stdout,
    ensure_ascii=False,
    separators=(",", ":"),
)
