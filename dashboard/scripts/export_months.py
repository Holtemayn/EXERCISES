from __future__ import annotations

import json
import os
from pathlib import Path
import sys

import duckdb


ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.getenv("CAFECASTER_DB_PATH", ROOT / "data" / "cafecaster.duckdb"))


def number(value):
    return float(value) if value is not None else 0


connection = duckdb.connect(str(DB_PATH), read_only=True)

monthly_observed = [{
    "month": row[0],
    "revenue": number(row[1]),
    "transactions": int(row[2]),
    "averageTicket": number(row[3]),
    "units": number(row[4]),
    "activeDays": int(row[5]),
} for row in connection.execute(
    """
    SELECT
        STRFTIME(sale_date, '%Y-%m') AS month,
        SUM(net_sales),
        COUNT(DISTINCT check_number),
        SUM(net_sales) / NULLIF(COUNT(DISTINCT check_number), 0),
        SUM(units),
        COUNT(DISTINCT sale_date)
    FROM analytics_sales
    GROUP BY 1
    ORDER BY 1
    """
).fetchall()]

if not monthly_observed:
    raise SystemExit("No sales are available in analytics_sales")


def next_month(value: str) -> str:
    year, month = map(int, value.split("-"))
    return f"{year + (month == 12):04d}-{1 if month == 12 else month + 1:02d}"


observed_by_month = {row["month"]: row for row in monthly_observed}
monthly = []
cursor = monthly_observed[0]["month"]
last_month = monthly_observed[-1]["month"]
while cursor <= last_month:
    monthly.append(observed_by_month.get(cursor, {
        "month": cursor,
        "revenue": 0,
        "transactions": 0,
        "averageTicket": 0,
        "units": 0,
        "activeDays": 0,
    }))
    cursor = next_month(cursor)

categories = [{
    "month": row[0],
    "category": row[1] or "Ukategoriseret",
    "revenue": number(row[2]),
    "units": number(row[3]),
    "transactions": int(row[4]),
} for row in connection.execute(
    """
    SELECT
        STRFTIME(sale_date, '%Y-%m') AS month,
        product_group,
        SUM(net_sales),
        SUM(units),
        COUNT(DISTINCT check_number)
    FROM analytics_sales
    GROUP BY 1, product_group
    ORDER BY 1, SUM(net_sales) DESC
    """
).fetchall()]

hours = [{
    "month": row[0],
    "hour": int(row[1]),
    "revenue": number(row[2]),
    "transactions": int(row[3]),
    "units": number(row[4]),
} for row in connection.execute(
    """
    SELECT
        STRFTIME(sale_date, '%Y-%m') AS month,
        sale_hour,
        SUM(net_sales),
        COUNT(DISTINCT check_number),
        SUM(units)
    FROM analytics_sales
    GROUP BY 1, sale_hour
    ORDER BY 1, sale_hour
    """
).fetchall()]

json.dump({
    "latestMonth": monthly[-1]["month"],
    "months": monthly,
    "categories": categories,
    "hours": hours,
}, sys.stdout, ensure_ascii=False, separators=(",", ":"))
