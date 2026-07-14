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

interval_rows = connection.execute("""
    WITH interval_definitions AS (
        SELECT range AS minute_of_day
        FROM range(540, 1320, 30)
    ),
    reporting_dates AS (
        SELECT DISTINCT shift_date AS staffing_date FROM planday_shifts
        UNION SELECT DISTINCT sale_date FROM training_clean_sales
        UNION SELECT DISTINCT target_date FROM demand_forecast_dayparts
    ),
    interval_keys AS (
        SELECT staffing_date, minute_of_day
        FROM reporting_dates CROSS JOIN interval_definitions
    ),
    shift_overlaps AS (
        SELECT
            shifts.shift_date AS staffing_date,
            intervals.minute_of_day,
            shifts.shift_id,
            shifts.employee_id,
            GREATEST(
                DATE_DIFF(
                    'second',
                    GREATEST(
                        shifts.start_at_local,
                        CAST(shifts.shift_date AS TIMESTAMP)
                            + intervals.minute_of_day * INTERVAL 1 MINUTE
                    ),
                    LEAST(
                        shifts.end_at_local,
                        CAST(shifts.shift_date AS TIMESTAMP)
                            + (intervals.minute_of_day + 30) * INTERVAL 1 MINUTE
                    )
                ),
                0
            ) / 3600.0 AS raw_overlap_hours,
            DATE_DIFF('second', shifts.start_at_local, shifts.end_at_local) / 3600.0
                AS raw_shift_hours,
            costs.duration_hours,
            costs.labor_cost
        FROM planday_shifts AS shifts
        CROSS JOIN interval_definitions AS intervals
        LEFT JOIN planday_shift_costs AS costs USING (shift_id)
        WHERE shifts.start_at_local IS NOT NULL
          AND shifts.end_at_local IS NOT NULL
          AND shifts.employee_id IS NOT NULL
          AND COALESCE(shifts.shift_status, '') != 'Open'
    ),
    scheduled AS (
        SELECT
            staffing_date,
            minute_of_day,
            SUM(
                raw_overlap_hours
                    * COALESCE(duration_hours / NULLIF(raw_shift_hours, 0), 1)
            ) AS planned_staff_hours,
            SUM(labor_cost * raw_overlap_hours / NULLIF(raw_shift_hours, 0))
                AS planned_labor_cost,
            COUNT(DISTINCT employee_id) AS planned_employees
        FROM shift_overlaps
        WHERE raw_overlap_hours > 0
        GROUP BY staffing_date, minute_of_day
    ),
    sales AS (
        SELECT
            sale_date AS staffing_date,
            FLOOR(minute_of_day / 30) * 30 AS minute_of_day,
            SUM(net_sales) AS actual_revenue
        FROM training_clean_sales
        WHERE minute_of_day BETWEEN 540 AND 1319
        GROUP BY sale_date, FLOOR(minute_of_day / 30) * 30
    ),
    latest_forecast AS (
        SELECT target_date AS staffing_date, daypart, predicted_net_sales
        FROM (
            SELECT *, ROW_NUMBER() OVER (
                PARTITION BY target_date, daypart
                ORDER BY created_at DESC, forecast_batch_id DESC
            ) AS row_number
            FROM demand_forecast_dayparts
        )
        WHERE row_number = 1
    ),
    forecast_intervals AS (
        SELECT
            keys.staffing_date,
            keys.minute_of_day,
            forecasts.predicted_net_sales * 0.5 / NULLIF(rules.duration_hours, 0)
                AS forecast_revenue,
            rules.minimum_average_headcount
        FROM interval_keys AS keys
        LEFT JOIN staffing_daypart_rules AS rules
          ON rules.is_active
         AND rules.daypart = CASE
              WHEN keys.minute_of_day BETWEEN 540 AND 659 THEN 'morning'
              WHEN keys.minute_of_day BETWEEN 660 AND 809 THEN 'lunch'
              WHEN keys.minute_of_day BETWEEN 810 AND 1079 THEN 'afternoon'
              WHEN keys.minute_of_day BETWEEN 1080 AND 1319 THEN 'evening'
         END
        LEFT JOIN latest_forecast AS forecasts
          ON forecasts.staffing_date = keys.staffing_date
         AND forecasts.daypart = rules.daypart
    )
    SELECT
        keys.staffing_date,
        keys.minute_of_day,
        COALESCE(scheduled.planned_staff_hours, 0) AS planned_staff_hours,
        scheduled.planned_labor_cost,
        COALESCE(scheduled.planned_employees, 0) AS planned_employees,
        sales.actual_revenue,
        forecast_intervals.forecast_revenue,
        forecast_intervals.minimum_average_headcount
    FROM interval_keys AS keys
    LEFT JOIN scheduled USING (staffing_date, minute_of_day)
    LEFT JOIN sales USING (staffing_date, minute_of_day)
    LEFT JOIN forecast_intervals USING (staffing_date, minute_of_day)
    ORDER BY staffing_date, minute_of_day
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
        "intervalMinutes": 30,
        "intervals": [[
            row[0].isoformat(), int(row[1]), number(row[2]), number(row[3]),
            int(row[4]), number(row[5]), number(row[6]), number(row[7]),
        ] for row in interval_rows],
    },
    sys.stdout,
    ensure_ascii=False,
    separators=(",", ":"),
)
