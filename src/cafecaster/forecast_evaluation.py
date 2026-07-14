from __future__ import annotations

from typing import Any

import numpy as np


EVALUATION_HORIZONS = (1, 3, 10)


def load_forecast_evaluation(
    connection: Any, *, limit: int = 14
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
    } for row in rows]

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
    return {
        "days": days,
        "metrics": metrics,
        "stored_forecasts": int(stored),
        "horizons": list(EVALUATION_HORIZONS),
    }
