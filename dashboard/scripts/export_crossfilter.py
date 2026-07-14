from __future__ import annotations

import json
import os
from pathlib import Path
import sys

import duckdb


ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.getenv("CAFECASTER_DB_PATH", ROOT / "data" / "cafecaster.duckdb"))


def number(value):
    return round(float(value or 0), 2)


connection = duckdb.connect(str(DB_PATH), read_only=True)

dates = [row[0] for row in connection.execute(
    "SELECT DISTINCT sale_date FROM analytics_sales ORDER BY sale_date"
).fetchall()]
date_index = {value: index for index, value in enumerate(dates)}

entities = connection.execute(
    """
    SELECT DISTINCT product_id, product_name, product_group
    FROM analytics_sales
    WHERE LOWER(product_name) NOT LIKE '%staff%'
    ORDER BY product_group, product_name, product_id
    """
).fetchall()
entity_index = {row: index for index, row in enumerate(entities)}

rows = []
for row in connection.execute(
    """
    SELECT
        sale_date,
        FLOOR((
            EXTRACT('hour' FROM sold_at AT TIME ZONE 'Europe/Copenhagen') * 60
            + EXTRACT('minute' FROM sold_at AT TIME ZONE 'Europe/Copenhagen')
        ) / 30)::INTEGER AS half_hour,
        product_id,
        product_name,
        product_group,
        SUM(net_sales) AS revenue,
        SUM(units) AS units
    FROM analytics_sales
    WHERE LOWER(product_name) NOT LIKE '%staff%'
    GROUP BY ALL
    ORDER BY sale_date, half_hour, product_group, product_name, product_id
    """
).fetchall():
    entity = (row[2], row[3], row[4])
    rows.append([
        date_index[row[0]],
        int(row[1]),
        entity_index[entity],
        number(row[5]),
        number(row[6]),
    ])

json.dump(
    {
        "latestDate": dates[-1].isoformat(),
        "dates": [value.isoformat() for value in dates],
        "entities": [[int(row[0]), row[1], row[2] or "Ukategoriseret"] for row in entities],
        "rows": rows,
    },
    sys.stdout,
    ensure_ascii=False,
    separators=(",", ":"),
)
