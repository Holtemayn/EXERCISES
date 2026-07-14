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
rows = connection.execute("""
    SELECT
        staffing_date,
        daypart,
        planned_staff_hours,
        planned_labor_cost,
        planned_shifts,
        planned_employees,
        actual_revenue,
        forecast_revenue,
        revenue_per_staff_hour_target,
        actual_revenue_per_staff_hour,
        forecast_revenue_per_staff_hour,
        actual_labor_cost_percent,
        forecast_labor_cost_percent,
        actual_staffing_status,
        forecast_staffing_status
        ,duration_hours
        ,minimum_average_headcount
        ,minimum_staff_hours
        ,variable_desired_staff_hours
        ,desired_staff_hours
        ,desired_average_headcount
        ,planned_minus_desired_staff_hours
    FROM staffing_sales_dayparts
    ORDER BY staffing_date,
        CASE daypart WHEN 'morning' THEN 1 WHEN 'lunch' THEN 2
                     WHEN 'afternoon' THEN 3 WHEN 'evening' THEN 4 END
""").fetchall()

json.dump(
    {
        "target": number(connection.execute("""
            SELECT revenue_per_staff_hour_target FROM staffing_rules
            WHERE is_active ORDER BY updated_at DESC LIMIT 1
        """).fetchone()[0]),
        "rows": [[
            row[0].isoformat(), row[1], number(row[2]), number(row[3]), int(row[4]),
            int(row[5]), number(row[6]), number(row[7]), number(row[8]), number(row[9]),
            number(row[10]), number(row[11]), number(row[12]), row[13], row[14],
            number(row[15]), number(row[16]), number(row[17]), number(row[18]),
            number(row[19]), number(row[20]), number(row[21]),
        ] for row in rows],
    },
    sys.stdout,
    ensure_ascii=False,
    separators=(",", ":"),
)
