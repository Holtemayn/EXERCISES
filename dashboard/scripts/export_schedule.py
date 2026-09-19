from __future__ import annotations

from datetime import date, timedelta
from calendar import monthrange
import json
import os
from pathlib import Path
from statistics import median
import sys

import duckdb


ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.getenv("CAFECASTER_DB_PATH", ROOT / "data" / "cafecaster.duckdb"))
FORECAST_PATH = Path(os.getenv(
    "CAFECASTER_FORECAST_PATH",
    ROOT / "artifacts" / "forecasting" / "latest-production-forecast.json",
))


def number(value):
    return None if value is None else round(float(value), 2)


def percentile(values, quantile):
    ordered = sorted(values)
    if not ordered:
        return 0
    position = (len(ordered) - 1) * quantile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


forecast = json.loads(FORECAST_PATH.read_text(encoding="utf-8"))
forecast_days = forecast.get("days", [])[:14]
start_date = date.fromisoformat(forecast_days[0]["date"])
horizon_days = max(168, min(730, int(os.getenv(
    "CAFECASTER_SCHEDULE_HORIZON_DAYS", "168"
))))
# Keep enough data for both the visible 12-week plan and a new 12-week plan
# beginning at the first day without any scheduled hours.
end_date = start_date + timedelta(days=horizon_days - 1)

with duckdb.connect(str(DB_PATH), read_only=True) as connection:
    target_row = connection.execute("""
        SELECT revenue_per_staff_hour_target FROM staffing_rules
        WHERE is_active ORDER BY updated_at DESC LIMIT 1
    """).fetchone()
    target = float(target_row[0]) if target_row else 800.0

    profile_rows = connection.execute("""
        WITH limits AS (
            SELECT MAX(sale_date) AS end_date,
                   MAX(sale_date) - INTERVAL 83 DAY AS start_date
            FROM training_clean_sales
        ), hourly AS (
            SELECT sale_date,
                   EXTRACT('isodow' FROM sale_date)::INTEGER - 1 AS weekday,
                   FLOOR(minute_of_day / 60)::INTEGER AS sale_hour,
                   SUM(net_sales) AS revenue
            FROM training_clean_sales, limits
            WHERE sale_date BETWEEN limits.start_date AND limits.end_date
              AND minute_of_day BETWEEN 480 AND 1379
            GROUP BY ALL
        ), daily AS (
            SELECT sale_date, weekday, SUM(revenue) AS daily_revenue
            FROM hourly GROUP BY sale_date, weekday
        )
        SELECT hourly.weekday, hourly.sale_hour,
               AVG(hourly.revenue / NULLIF(daily.daily_revenue, 0)) AS share
        FROM hourly JOIN daily USING (sale_date, weekday)
        GROUP BY hourly.weekday, hourly.sale_hour
        ORDER BY hourly.weekday, hourly.sale_hour
    """).fetchall()
    profiles = {str(day): [0.0] * 15 for day in range(7)}
    for weekday, hour, share in profile_rows:
        if 8 <= hour < 23:
            profiles[str(weekday)][hour - 8] = float(share or 0)
    for values in profiles.values():
        total = sum(values) or 1
        values[:] = [round(value / total, 6) for value in values]

    daily_rows = connection.execute("""
        SELECT sale_date, SUM(net_sales) AS revenue
        FROM training_clean_sales
        GROUP BY sale_date
        ORDER BY sale_date
    """).fetchall()

    shift_rows = connection.execute("""
        SELECT s.shift_id, s.shift_date, s.start_at_local, s.end_at_local,
               s.employee_id, s.shift_status,
               COALESCE(c.duration_hours,
                   DATE_DIFF('minute', s.start_at_local, s.end_at_local) / 60.0),
               c.labor_cost
        FROM planday_shifts AS s
        LEFT JOIN planday_shift_costs AS c USING (shift_id)
        WHERE s.shift_date BETWEEN ? AND ?
          AND s.start_at_local IS NOT NULL AND s.end_at_local IS NOT NULL
          AND s.employee_id IS NOT NULL
          AND COALESCE(s.shift_status, '') != 'Open'
        ORDER BY s.shift_date, s.start_at_local, s.employee_id
    """, [start_date, end_date]).fetchall()

    cost_row = connection.execute("""
        SELECT SUM(labor_cost) / NULLIF(SUM(duration_hours), 0)
        FROM planday_shift_costs
        WHERE duration_hours > 0 AND labor_cost IS NOT NULL
    """).fetchone()
    average_hourly_cost = float(cost_row[0]) if cost_row and cost_row[0] else 175.0

forecast_by_date = {row["date"]: row for row in forecast_days}
daily_revenue = {row[0]: float(row[1]) for row in daily_rows}
history_start = min(daily_revenue)
history_end = max(daily_revenue)
complete_years = [
    year for year in range(history_start.year, history_end.year + 1)
    if date(year, 1, 1) >= history_start and date(year, 12, 31) <= history_end
]

annual_weekday_average = {}
for year in complete_years:
    for weekday in range(7):
        values = [
            revenue for value, revenue in daily_revenue.items()
            if value.year == year and value.weekday() == weekday
        ]
        if values:
            annual_weekday_average[(year, weekday)] = sum(values) / len(values)

weekday_growth = {}
for weekday in range(7):
    growth_rates = []
    for previous_year, current_year in zip(complete_years, complete_years[1:]):
        previous = annual_weekday_average.get((previous_year, weekday))
        current = annual_weekday_average.get((current_year, weekday))
        if previous and current:
            growth_rates.append(current / previous - 1)
    weekday_growth[weekday] = median(growth_rates) if growth_rates else 0.0


def seasonal_growth_cap(target_date):
    if target_date.month in (3, 4, 5):
        return 0.18
    if target_date.month in (6, 7, 8):
        return 0.10
    if target_date.month in (9, 10, 11):
        return 0.125
    return 0.15


def comparable_weekdays(target_date):
    observations = []
    for year in complete_years:
        anniversary = date(year, target_date.month, min(target_date.day, monthrange(year, target_date.month)[1]))
        center = anniversary + timedelta(days=(target_date.weekday() - anniversary.weekday() + 3) % 7 - 3)
        for week_offset in range(-3, 4):
            value = center + timedelta(days=week_offset * 7)
            revenue = daily_revenue.get(value)
            if revenue is not None:
                observations.append((value, revenue))
    return observations


def historical_prediction(target_date):
    growth_cap = seasonal_growth_cap(target_date)
    growth = min(weekday_growth[target_date.weekday()], growth_cap)
    observations = comparable_weekdays(target_date)
    projected = [
        revenue * (1 + growth) ** (target_date.year - value.year)
        for value, revenue in observations
    ]
    return {
        "revenue": percentile(projected, 0.40),
        "percentile": 0.40,
        "growth_rate": growth,
        "growth_cap": growth_cap,
        "reference_count": len(observations),
        "reference_years": sorted({value.year for value, _ in observations}),
    }


naive_2026_rows = []
for value, actual in daily_revenue.items():
    if value.year != 2026 or value < date(2026, 3, 1):
        continue
    prediction = historical_prediction(value)
    if prediction["reference_count"]:
        naive_2026_rows.append((value, actual, prediction["revenue"]))

naive_2026_evaluation = {
    "year": 2026,
    "mae": number(sum(
        abs(predicted - actual) for _, actual, predicted in naive_2026_rows
    ) / len(naive_2026_rows)) if naive_2026_rows else None,
    "bias": number(sum(
        predicted - actual for _, actual, predicted in naive_2026_rows
    ) / len(naive_2026_rows)) if naive_2026_rows else None,
    "observations": len(naive_2026_rows),
    "from_date": naive_2026_rows[0][0].isoformat() if naive_2026_rows else None,
    "through_date": naive_2026_rows[-1][0].isoformat() if naive_2026_rows else None,
}


long_days = []
for offset in range(horizon_days):
    value = start_date + timedelta(days=offset)
    key = value.isoformat()
    source = forecast_by_date.get(key)
    historical = historical_prediction(value) if not source else None
    long_days.append({
        "date": key,
        "revenue": round(float(source["xgb"]), 2) if source else round(historical["revenue"], 2),
        "source": "forecast" if source else "historical_weekday",
        "growth_rate": None if source else round(historical["growth_rate"], 6),
        "growth_cap": None if source else round(historical["growth_cap"], 6),
        "forecast_percentile": None if source else historical["percentile"],
        "reference_count": None if source else historical["reference_count"],
        "reference_years": [] if source else historical["reference_years"],
        "temperature_max": number(source.get("temperature_max")) if source else None,
        "precipitation_sum": number(source.get("precipitation_sum")) if source else None,
        "sunshine_hours": number(source.get("sunshine_hours")) if source else None,
        "events": [value for value in [
            source.get("calendar_events") if source else None,
            source.get("business_events") if source else None,
        ] if value],
    })

payload = {
    "generated_at": forecast.get("generated_at"),
    "training_through": forecast.get("training_through"),
    "target": target,
    "average_hourly_cost": round(average_hourly_cost, 2),
    "shift_lengths": [6, 8],
    "min_shift_hours": 6,
    "max_shift_hours": 8,
    "minimum_staff": 2,
    "max_overstaff_ratio": 0.20,
    "overstaff_penalty": 1.25,
    "opening_hour": 8,
    "closing_hour": 23,
    "hour_profiles": profiles,
    "naive_forecast_evaluation": naive_2026_evaluation,
    "days": long_days,
    "planday_shifts": [{
        "id": int(row[0]),
        "date": row[1].isoformat(),
        "start": row[2].strftime("%H:%M"),
        "end": row[3].strftime("%H:%M"),
        "employee": f"Medarbejder {row[4]}",
        "status": row[5],
        "hours": number(row[6]),
        "cost": number(row[7]),
    } for row in shift_rows],
}

json.dump(payload, sys.stdout, ensure_ascii=False, separators=(",", ":"))
