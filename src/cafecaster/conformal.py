from __future__ import annotations

from collections import defaultdict
from math import ceil
from typing import Any, Iterable


DEFAULT_ALPHA = 0.05
MIN_CALIBRATION_OBSERVATIONS = 19
MAX_CALIBRATION_OBSERVATIONS = 365
MODEL_KEYS = ("xgb", "summer_xgb", "tft")


def horizon_bucket(horizon: int) -> str:
    if horizon <= 3:
        return "1-3"
    if horizon <= 7:
        return "4-7"
    return "8-15"


def conformal_radius(
    residuals: Iterable[float], *, alpha: float = DEFAULT_ALPHA
) -> float | None:
    """Return the finite-sample split-conformal absolute-error quantile.

    A bounded 95% interval is not claimed until at least 19 completed errors
    exist. For alpha=.05 this is the smallest sample where the corrected rank
    ceil((n + 1) * (1 - alpha)) is present in the observed residuals.
    """
    values = sorted(abs(float(value)) for value in residuals)
    if not values or not 0 < alpha < 1:
        return None
    rank = ceil((len(values) + 1) * (1 - alpha))
    if rank > len(values):
        return None
    return values[rank - 1]


def _model_key(model_version: str) -> str | None:
    suffix = model_version.rsplit(":", 1)[-1]
    return suffix if suffix in MODEL_KEYS else None


def load_historical_errors(
    connection: Any,
    *,
    before_date: Any,
    max_observations: int = MAX_CALIBRATION_OBSERVATIONS,
) -> dict[str, list[dict[str, Any]]]:
    """Load latest completed production errors without looking into the future."""
    columns = {
        row[1] for row in connection.execute(
            "PRAGMA table_info('demand_forecast_daily')"
        ).fetchall()
    }
    stored_horizon = "forecast_horizon" if "forecast_horizon" in columns else "NULL"
    rows = connection.execute(f"""
        SELECT model_version, target_date, predicted_net_sales,
               COALESCE(
                   {stored_horizon},
                   DATE_DIFF(
                       'day',
                       CAST(created_at AT TIME ZONE 'Europe/Copenhagen' AS DATE),
                       target_date
                   ) + 1
               ) AS horizon,
               quality.cleaned_net_sales,
               ROW_NUMBER() OVER (
                   PARTITION BY model_version, target_date, COALESCE(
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
        JOIN training_day_quality AS quality
          ON quality.sale_date = demand_forecast_daily.target_date
        WHERE target_date < ?
          AND quality.is_baseline_eligible
          AND predicted_net_sales IS NOT NULL
    """, [before_date]).fetchall()
    errors: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for model_version, target_date, predicted, horizon, actual, recency in rows:
        model = _model_key(model_version)
        if model is None or recency != 1 or horizon is None or int(horizon) < 1:
            continue
        errors[model].append({
            "date": target_date,
            "horizon": int(horizon),
            "residual": abs(float(actual) - float(predicted)),
        })
    for model in errors:
        errors[model].sort(key=lambda row: row["date"], reverse=True)
        errors[model] = errors[model][:max_observations]
    return dict(errors)


def build_calibration(
    errors: dict[str, list[dict[str, Any]]],
    *,
    alpha: float = DEFAULT_ALPHA,
    minimum: int = MIN_CALIBRATION_OBSERVATIONS,
) -> dict[str, dict[str, dict[str, Any]]]:
    calibrations: dict[str, dict[str, dict[str, Any]]] = {}
    for model in MODEL_KEYS:
        model_rows = errors.get(model, [])
        pooled = [row["residual"] for row in model_rows]
        model_calibration: dict[str, dict[str, Any]] = {}
        for bucket in ("1-3", "4-7", "8-15"):
            bucket_values = [
                row["residual"] for row in model_rows
                if horizon_bucket(row["horizon"]) == bucket
            ]
            source = bucket
            values = bucket_values
            if len(values) < minimum:
                source = "all_horizons"
                values = pooled
            radius = conformal_radius(values, alpha=alpha) if len(values) >= minimum else None
            model_calibration[bucket] = {
                "available": radius is not None,
                "radius": None if radius is None else round(radius, 2),
                "observations": len(values),
                "source": source,
                "target_coverage": 1 - alpha,
                "empirical_coverage": (
                    None if radius is None or not values
                    else sum(value <= radius for value in values) / len(values)
                ),
            }
        calibrations[model] = model_calibration
    return calibrations


def calibration_for_forecast(
    connection: Any, *, before_date: Any, alpha: float = DEFAULT_ALPHA
) -> dict[str, dict[str, dict[str, Any]]]:
    return build_calibration(
        load_historical_errors(connection, before_date=before_date), alpha=alpha
    )


def prediction_interval(
    prediction: float,
    *,
    model: str,
    horizon: int,
    calibration: dict[str, dict[str, dict[str, Any]]],
) -> dict[str, Any] | None:
    details = calibration.get(model, {}).get(horizon_bucket(horizon))
    if not details or not details["available"]:
        return None
    radius = float(details["radius"])
    return {
        "lower": round(max(0.0, float(prediction) - radius), 2),
        "upper": round(float(prediction) + radius, 2),
        "coverage": details["target_coverage"],
        "observations": details["observations"],
        "scope": details["source"],
        "method": "rolling_split_conformal_absolute_error",
    }
