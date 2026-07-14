from __future__ import annotations

import json
import os
from pathlib import Path

import duckdb


ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.getenv("CAFECASTER_DB_PATH", ROOT / "data" / "cafecaster.duckdb"))


def decimal_number(value):
    return float(value) if value is not None else 0


connection = duckdb.connect(str(DB_PATH), read_only=True)
latest_date = connection.execute("SELECT MAX(sale_date) FROM analytics_daily").fetchone()[0]
if latest_date is None:
    raise SystemExit("No sales are available in analytics_daily")

daily_rows = connection.execute(
    """
    SELECT sale_date, net_sales, transactions, average_ticket
    FROM analytics_daily
    ORDER BY sale_date
    """
).fetchall()

days = [{
    "date": row[0].isoformat(),
    "revenue": decimal_number(row[1]),
    "transactions": int(row[2]),
    "averageTicket": decimal_number(row[3]),
} for row in daily_rows]

months = [{
    "month": row[0],
    "revenue": decimal_number(row[1]),
    "transactions": int(row[2]),
    "activeDays": int(row[3]),
} for row in connection.execute(
    """
    SELECT STRFTIME(sale_date, '%Y-%m'), SUM(net_sales), SUM(transactions), COUNT(*)
    FROM analytics_daily
    GROUP BY 1
    ORDER BY 1
    """
).fetchall()]

categories = [{
    "date": row[0].isoformat(),
    "category": row[1] or "Ukategoriseret",
    "revenue": decimal_number(row[2]),
    "units": decimal_number(row[3]),
    "transactions": int(row[4]),
} for row in connection.execute(
    """
    WITH ranked AS (
        SELECT
            sale_date,
            product_group,
            SUM(net_sales) AS net_sales,
            SUM(units) AS units,
            COUNT(DISTINCT check_number) AS transactions,
            ROW_NUMBER() OVER (
                PARTITION BY sale_date
                ORDER BY SUM(net_sales) DESC
            ) AS rank
        FROM analytics_sales
        GROUP BY sale_date, product_group
    )
    SELECT sale_date, product_group, net_sales, units, transactions
    FROM ranked
    WHERE rank <= 8
    ORDER BY sale_date, rank
    """
).fetchall()]

hours = [{
    "date": row[0].isoformat(),
    "hour": int(row[1]),
    "revenue": decimal_number(row[2]),
    "transactions": int(row[3]),
    "units": decimal_number(row[4]),
} for row in connection.execute(
    """
    SELECT sale_date, sale_hour, SUM(net_sales),
           COUNT(DISTINCT check_number), SUM(units)
    FROM analytics_sales
    GROUP BY sale_date, sale_hour
    ORDER BY sale_date, sale_hour
    """
).fetchall()]

json.dump({
    "latestDate": latest_date.isoformat(),
    "months": months,
    "days": days,
    "categories": categories,
    "hours": hours,
}, fp=__import__("sys").stdout, ensure_ascii=False, separators=(",", ":"))
