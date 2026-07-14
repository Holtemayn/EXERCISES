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

days = [{
    "date": row[0].isoformat(),
    "year": int(row[1]),
    "week": int(row[2]),
    "weekday": int(row[3]),
    "revenue": number(row[4]),
    "transactions": int(row[5]),
    "averageTicket": number(row[6]),
} for row in connection.execute(
    """
    SELECT
        sale_date,
        EXTRACT('isoyear' FROM sale_date),
        EXTRACT('week' FROM sale_date),
        EXTRACT('isodow' FROM sale_date),
        net_sales,
        transactions,
        average_ticket
    FROM analytics_daily
    ORDER BY sale_date
    """
).fetchall()]

products = [{
    "year": int(row[0]),
    "weekday": int(row[1]),
    "product": row[2] or "Unavngivet produkt",
    "category": row[3] or "Ukategoriseret",
    "revenue": number(row[4]),
    "units": number(row[5]),
    "transactions": int(row[6]),
} for row in connection.execute(
    """
    WITH aggregated AS (
        SELECT
            EXTRACT('isoyear' FROM sale_date)::INTEGER AS iso_year,
            weekday_number,
            product_id,
            product_name,
            product_group,
            SUM(net_sales) AS revenue,
            SUM(units) AS units,
            COUNT(DISTINCT check_number) AS transactions
        FROM analytics_sales
        GROUP BY 1, 2, 3, 4, 5
    ),
    ranked AS (
        SELECT *, ROW_NUMBER() OVER (
            PARTITION BY iso_year, weekday_number
            ORDER BY revenue DESC
        ) AS rank
        FROM aggregated
    )
    SELECT iso_year, weekday_number, product_name, product_group,
           revenue, units, transactions
    FROM ranked
    WHERE rank <= 10
    ORDER BY iso_year, weekday_number, rank
    """
).fetchall()]

hours = [{
    "year": int(row[0]),
    "weekday": int(row[1]),
    "hour": int(row[2]),
    "revenue": number(row[3]),
    "transactions": int(row[4]),
    "units": number(row[5]),
} for row in connection.execute(
    """
    SELECT
        EXTRACT('isoyear' FROM sale_date)::INTEGER AS iso_year,
        weekday_number,
        sale_hour,
        SUM(net_sales),
        COUNT(DISTINCT check_number),
        SUM(units)
    FROM analytics_sales
    GROUP BY 1, 2, 3
    ORDER BY 1, 2, 3
    """
).fetchall()]

json.dump({
    "latestDate": days[-1]["date"],
    "days": days,
    "products": products,
    "hours": hours,
}, sys.stdout, ensure_ascii=False, separators=(",", ":"))
