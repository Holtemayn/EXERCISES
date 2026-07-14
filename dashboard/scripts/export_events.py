from __future__ import annotations

import json
import os
from pathlib import Path
import sys

import duckdb


ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.getenv("CAFECASTER_DB_PATH", ROOT / "data" / "cafecaster.duckdb"))
connection = duckdb.connect(str(DB_PATH), read_only=True)

events = [{
    "date": row[0].isoformat(),
    "names": row[1],
    "types": row[2].split(" · "),
    "rawRevenue": float(row[3]),
    "cleanRevenue": float(row[4]),
    "excludedLines": int(row[5] - row[6]),
} for row in connection.execute(
    """
    SELECT
        quality.sale_date,
        quality.event_names,
        quality.event_types,
        quality.raw_net_sales,
        quality.cleaned_net_sales,
        quality.raw_sale_lines,
        quality.cleaned_sale_lines
    FROM training_day_quality AS quality
    WHERE quality.is_event_day
    ORDER BY quality.sale_date
    """
).fetchall()]

json.dump({"events": events}, sys.stdout, ensure_ascii=False, separators=(",", ":"))
