from __future__ import annotations

from typing import Any

import numpy as np


EVALUATION_HORIZONS = (1, 3, 10)
EVALUATION_MODELS = ("xgb", "summer_xgb", "tft")


def load_forecast_evaluation(
    connection: Any, *, limit: int = 180
) -> dict[str, Any]:
    """Join stored XGBoost forecasts to later observed cleaned sales.

    New forecasts carry an explicit horizon. Legacy forecasts fall back to the
    local Copenhagen creation date so existing history remains usable.
    """
    columns = {
        row[1] for row in connection.execute(
            "PRAGMA table_info('demand_forecast_daily')"
        ).fetchall()
    }
    stored_horizon = "forecast_horizon" if "forecast_horizon" in columns else "NULL"
    rows = connection.execute(f"""
        WITH forecasts AS (
            SELECT
                target_date,
                predicted_net_sales,
                COALESCE(
                    {stored_horizon},
                    DATE_DIFF(
                        'day',
                        CAST(created_at AT TIME ZONE 'Europe/Copenhagen' AS DATE),
                        target_date
                    ) + 1
                ) AS horizon,
                created_at,
                ROW_NUMBER() OVER (
                    PARTITION BY target_date, COALESCE(
                        {stored_horizon},
                        DATE_DIFF(
                            'day',
                            CAST(created_at AT TIME ZONE 'Europe/Copenhagen' AS DATE),
                            target_date
                        ) + 1
                    )
                    ORDER BY created_at DESC
                ) AS recency
            FROM demand_forecast_daily
            WHERE model_version LIKE '%:xgb'
        ),
        evaluated AS (
            SELECT
                quality.sale_date,
                quality.cleaned_net_sales AS actual,
                MAX(predicted_net_sales) FILTER (
                    WHERE horizon = 1 AND recency = 1
                ) AS forecast_1,
                MAX(predicted_net_sales) FILTER (
                    WHERE horizon = 3 AND recency = 1
                ) AS forecast_3,
                MAX(predicted_net_sales) FILTER (
                    WHERE horizon = 10 AND recency = 1
                ) AS forecast_10
            FROM training_day_quality AS quality
            LEFT JOIN forecasts ON forecasts.target_date = quality.sale_date
            GROUP BY quality.sale_date, quality.cleaned_net_sales
            HAVING COUNT(*) FILTER (
                WHERE recency = 1 AND horizon IN (1, 3, 10)
            ) > 0
            ORDER BY quality.sale_date DESC
            LIMIT ?
        )
        SELECT * FROM evaluated ORDER BY sale_date
    """, [limit]).fetchall()
    days = [{
        "date": row[0].isoformat(),
        "actual": float(row[1]),
        "forecast_1": None if row[2] is None else float(row[2]),
        "forecast_3": None if row[3] is None else float(row[3]),
        "forecast_10": None if row[4] is None else float(row[4]),
        "actual_weather": None,
        "forecasts": {},
        "events": [],
    } for row in rows]

    if days:
        dates = [day["date"] for day in days]
        placeholders = ",".join("?" for _ in dates)
        by_date = {day["date"]: day for day in days}

        event_rows = connection.execute(f"""
            SELECT sale_date, event_names, event_types
            FROM training_day_quality
            WHERE sale_date IN ({placeholders})
        """, dates).fetchall()
        for value, names, types in event_rows:
            if names:
                by_date[value.isoformat()]["events"] = [
                    {"names": names, "types": types or ""}
                ]

        observed_rows = connection.execute(f"""
            SELECT weather_date,
                   AVG(temperature_2m), MAX(temperature_2m),
                   SUM(precipitation), SUM(sunshine_duration) / 3600.0,
                   AVG(wind_speed_10m)
            FROM weather_observed_hourly
            WHERE weather_date IN ({placeholders})
              AND weather_hour >= 8 AND weather_hour < 22
            GROUP BY weather_date
        """, dates).fetchall()
        for row in observed_rows:
            by_date[row[0].isoformat()]["actual_weather"] = {
                "temperature_mean": None if row[1] is None else float(row[1]),
                "temperature_max": None if row[2] is None else float(row[2]),
                "precipitation_sum": None if row[3] is None else float(row[3]),
                "sunshine_hours": None if row[4] is None else float(row[4]),
                "wind_speed_mean": None if row[5] is None else float(row[5]),
            }

        detail_rows = connection.execute(f"""
            SELECT target_date, predicted_net_sales, horizon, created_at,
                   explanation
            FROM (
                SELECT target_date, predicted_net_sales,
                       COALESCE(
                           {stored_horizon},
                           DATE_DIFF(
                               'day',
                               CAST(created_at AT TIME ZONE 'Europe/Copenhagen' AS DATE),
                               target_date
                           ) + 1
                       ) AS horizon,
                       created_at, explanation,
                       ROW_NUMBER() OVER (
                           PARTITION BY target_date, COALESCE(
                               {stored_horizon},
                               DATE_DIFF(
                                   'day',
                                   CAST(created_at AT TIME ZONE 'Europe/Copenhagen' AS DATE),
                                   target_date
                               ) + 1
                           )
                           ORDER BY created_at DESC
                       ) AS recency
                FROM demand_forecast_daily
                WHERE model_version LIKE '%:xgb'
                  AND target_date IN ({placeholders})
            )
            WHERE recency = 1 AND horizon IN (1, 3, 10)
            ORDER BY target_date, horizon
        """, dates).fetchall()

        weather_rows = connection.execute(f"""
            SELECT weather_date, forecast_run_at,
                   AVG(temperature_2m), MAX(temperature_2m),
                   SUM(precipitation), SUM(sunshine_duration) / 3600.0,
                   AVG(wind_speed_10m)
            FROM weather_forecast_hourly
            WHERE weather_date IN ({placeholders})
              AND weather_hour >= 8 AND weather_hour < 22
            GROUP BY weather_date, forecast_run_at
            ORDER BY weather_date, forecast_run_at
        """, dates).fetchall()
        weather_by_date: dict[str, list[tuple[Any, dict[str, float | None]]]] = {}
        for row in weather_rows:
            weather_by_date.setdefault(row[0].isoformat(), []).append((row[1], {
                "temperature_mean": None if row[2] is None else float(row[2]),
                "temperature_max": None if row[3] is None else float(row[3]),
                "precipitation_sum": None if row[4] is None else float(row[4]),
                "sunshine_hours": None if row[5] is None else float(row[5]),
                "wind_speed_mean": None if row[6] is None else float(row[6]),
            }))

        for value, predicted, horizon, created_at, explanation in detail_rows:
            key = value.isoformat()
            candidates = [
                item for item in weather_by_date.get(key, [])
                if item[0] <= created_at
            ]
            weather_run, weather = candidates[-1] if candidates else (None, None)
            by_date[key]["forecasts"][str(horizon)] = {
                "value": float(predicted),
                "created_at": created_at.isoformat(),
                "weather_run_at": weather_run.isoformat() if weather_run else None,
                "weather": weather,
                "explanation": explanation,
            }

    metrics = {}
    for horizon in EVALUATION_HORIZONS:
        key = f"forecast_{horizon}"
        pairs = [(day["actual"], day[key]) for day in days if day[key] is not None]
        actual = np.asarray([pair[0] for pair in pairs], dtype=float)
        predicted = np.asarray([pair[1] for pair in pairs], dtype=float)
        absolute = np.abs(predicted - actual)
        denominator = float(np.abs(actual).sum())
        metrics[str(horizon)] = {
            "observations": len(pairs),
            "mae": float(absolute.mean()) if len(pairs) else None,
            "wape": float(absolute.sum() / denominator) if denominator else None,
            "bias": float((predicted - actual).sum() / denominator)
            if denominator else None,
        }
    stored = connection.execute(
        "SELECT COUNT(*) FROM demand_forecast_daily"
    ).fetchone()[0]
    model_rows = connection.execute(f"""
        WITH forecasts AS (
            SELECT
                target_date,
                predicted_net_sales,
                CASE
                    WHEN model_version LIKE '%:summer_xgb' THEN 'summer_xgb'
                    WHEN model_version LIKE '%:tft' THEN 'tft'
                    WHEN model_version LIKE '%:xgb' THEN 'xgb'
                END AS model,
                COALESCE(
                    {stored_horizon},
                    DATE_DIFF(
                        'day',
                        CAST(created_at AT TIME ZONE 'Europe/Copenhagen' AS DATE),
                        target_date
                    ) + 1
                ) AS horizon,
                ROW_NUMBER() OVER (
                    PARTITION BY target_date,
                        CASE
                            WHEN model_version LIKE '%:summer_xgb' THEN 'summer_xgb'
                            WHEN model_version LIKE '%:tft' THEN 'tft'
                            WHEN model_version LIKE '%:xgb' THEN 'xgb'
                        END
                    ORDER BY created_at DESC
                ) AS recency
            FROM demand_forecast_daily
            WHERE model_version LIKE '%:xgb'
               OR model_version LIKE '%:summer_xgb'
               OR model_version LIKE '%:tft'
        ), evaluated AS (
            SELECT
                quality.sale_date,
                quality.cleaned_net_sales AS actual,
                MAX(predicted_net_sales) FILTER (
                    WHERE model = 'xgb' AND recency = 1 AND horizon = 1
                ) AS xgb,
                MAX(predicted_net_sales) FILTER (
                    WHERE model = 'summer_xgb' AND recency = 1 AND horizon = 1
                ) AS summer_xgb,
                MAX(predicted_net_sales) FILTER (
                    WHERE model = 'tft' AND recency = 1 AND horizon = 1
                ) AS tft
            FROM training_day_quality AS quality
            LEFT JOIN forecasts ON forecasts.target_date = quality.sale_date
            GROUP BY quality.sale_date, quality.cleaned_net_sales
            HAVING COUNT(*) FILTER (WHERE recency = 1 AND horizon = 1) > 0
            ORDER BY quality.sale_date DESC
            LIMIT ?
        )
        SELECT * FROM evaluated ORDER BY sale_date
    """, [limit]).fetchall()
    model_days = [{
        "date": row[0].isoformat(),
        "actual": float(row[1]),
        "xgb": None if row[2] is None else float(row[2]),
        "summer_xgb": None if row[3] is None else float(row[3]),
        "tft": None if row[4] is None else float(row[4]),
    } for row in model_rows]
    model_metrics = {}
    for model in EVALUATION_MODELS:
        pairs = [
            (day["actual"], day[model])
            for day in model_days if day[model] is not None
        ]
        actual = np.asarray([pair[0] for pair in pairs], dtype=float)
        predicted = np.asarray([pair[1] for pair in pairs], dtype=float)
        absolute = np.abs(predicted - actual)
        denominator = float(np.abs(actual).sum())
        model_metrics[model] = {
            "observations": len(pairs),
            "mae": float(absolute.mean()) if len(pairs) else None,
            "wape": float(absolute.sum() / denominator) if denominator else None,
            "bias": float((predicted - actual).sum() / denominator)
            if denominator else None,
        }
    return {
        "days": days,
        "metrics": metrics,
        "stored_forecasts": int(stored),
        "horizons": list(EVALUATION_HORIZONS),
        "model_days": model_days,
        "model_metrics": model_metrics,
        "models": list(EVALUATION_MODELS),
    }
