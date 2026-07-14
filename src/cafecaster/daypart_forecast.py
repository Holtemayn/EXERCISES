from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
import math
from pathlib import Path
from typing import Any

import numpy as np

from .production_forecast import _vacation


DAYPARTS = ("morning", "lunch", "afternoon", "evening")
DAYPART_XGB_PARAMETERS = {
    "objective": "reg:squarederror",
    "learning_rate": 0.03,
    "n_estimators": 600,
    "max_depth": 3,
    "min_child_weight": 10.0,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "reg_alpha": 1.0,
    "reg_lambda": 10.0,
}


@dataclass(frozen=True)
class DaypartDemand:
    demand_date: date
    daypart: str
    share: float | None
    is_public_holiday: bool = False
    is_observance: bool = False
    temperature_mean: float | None = None
    precipitation_sum: float | None = None
    sunshine_hours: float | None = None
    wind_speed_mean: float | None = None


def load_training_dayparts(connection: Any) -> list[DaypartDemand]:
    rows = connection.execute("""
        WITH parts AS (
            SELECT sale_date, daypart, net_sales,
                   SUM(net_sales) OVER (PARTITION BY sale_date) AS daily_sales
            FROM features_training_dayparts_clean
            WHERE daypart IN ('morning', 'lunch', 'afternoon', 'evening')
        )
        SELECT p.sale_date, p.daypart, p.net_sales / NULLIF(p.daily_sales, 0),
               COALESCE(c.is_public_holiday, FALSE),
               COALESCE(c.is_observance, FALSE),
               w.temperature_mean, w.precipitation_sum, w.sunshine_hours,
               w.wind_speed_mean
        FROM parts AS p
        LEFT JOIN calendar_daily AS c ON c.event_date = p.sale_date
        LEFT JOIN weather_observed_dayparts AS w
          ON w.weather_date = p.sale_date AND w.daypart = p.daypart
        WHERE p.daily_sales > 0
        ORDER BY p.sale_date,
          CASE p.daypart WHEN 'morning' THEN 1 WHEN 'lunch' THEN 2
            WHEN 'afternoon' THEN 3 WHEN 'evening' THEN 4 END
    """).fetchall()
    return [DaypartDemand(
        row[0], row[1], float(row[2]), bool(row[3]), bool(row[4]),
        row[5], row[6], row[7], row[8],
    ) for row in rows]


def load_future_dayparts(connection: Any, dates: list[date]) -> list[DaypartDemand]:
    rows = connection.execute("""
        WITH requested_dates AS (
            SELECT UNNEST(?::DATE[]) AS weather_date
        ),
        requested_parts AS (
            SELECT dates.weather_date, parts.daypart
            FROM requested_dates AS dates
            CROSS JOIN (
                VALUES ('morning', 1), ('lunch', 2),
                       ('afternoon', 3), ('evening', 4)
            ) AS parts(daypart, sort_order)
        )
        SELECT requested.weather_date, requested.daypart, NULL,
               COALESCE(c.is_public_holiday, FALSE),
               COALESCE(c.is_observance, FALSE),
               weather.temperature_mean, weather.precipitation_sum,
               weather.sunshine_hours, weather.wind_speed_mean
        FROM requested_parts AS requested
        LEFT JOIN features_forecast_dayparts AS weather
          ON weather.weather_date = requested.weather_date
         AND weather.daypart = requested.daypart
        LEFT JOIN calendar_daily AS c
          ON c.event_date = requested.weather_date
        ORDER BY requested.weather_date,
          CASE requested.daypart WHEN 'morning' THEN 1 WHEN 'lunch' THEN 2
            WHEN 'afternoon' THEN 3 WHEN 'evening' THEN 4 END
    """, [dates]).fetchall()
    return [DaypartDemand(
        row[0], row[1], None, bool(row[3]), bool(row[4]),
        row[5], row[6], row[7], row[8],
    ) for row in rows]


class DaypartFeatureBuilder:
    def __init__(self, training_start: date) -> None:
        self.training_start = training_start
        self.history: dict[tuple[date, str], float] = {}
        self.by_part_weekday: dict[tuple[str, int], list[tuple[date, float]]] = {}

    def fit(self, rows: list[DaypartDemand]) -> "DaypartFeatureBuilder":
        for row in rows:
            if row.share is None:
                continue
            self.history[(row.demand_date, row.daypart)] = row.share
            key = (row.daypart, row.demand_date.weekday())
            self.by_part_weekday.setdefault(key, []).append((row.demand_date, row.share))
        return self

    def row(self, value: DaypartDemand, origin: date) -> list[float]:
        weekday = value.demand_date.weekday()
        part_index = DAYPARTS.index(value.daypart)
        day_index = (value.demand_date - self.training_start).days
        comparable = [share for current, share in self.by_part_weekday.get(
            (value.daypart, weekday), []
        ) if current < origin][-8:]
        lags = [
            self.history.get((value.demand_date - timedelta(days=days), value.daypart), math.nan)
            if value.demand_date - timedelta(days=days) < origin else math.nan
            for days in (7, 14, 28)
        ]
        angle = 2 * math.pi * day_index / 365.25
        weather = (
            value.temperature_mean, value.precipitation_sum,
            value.sunshine_hours, value.wind_speed_mean,
        )
        return [
            float(day_index),
            *[float(weekday == candidate) for candidate in range(7)],
            *[float(part_index == candidate) for candidate in range(4)],
            float(value.is_public_holiday), float(value.is_observance),
            float(_vacation(value.demand_date)), math.sin(angle), math.cos(angle),
            *[math.nan if item is None else float(item) for item in weather],
            *lags,
            float(np.mean(comparable[-4:])) if comparable else math.nan,
            float(np.mean(comparable)) if comparable else math.nan,
        ]


def train_daypart_model(
    connection: Any, training_start: date, origin: date, path: Path
) -> dict[str, Any]:
    from xgboost import XGBRegressor

    rows = [
        row for row in load_training_dayparts(connection)
        if training_start <= row.demand_date < origin
    ]
    builder = DaypartFeatureBuilder(training_start).fit(rows)
    eligible = [
        row for row in rows if row.demand_date >= training_start + timedelta(days=90)
    ]
    x = np.asarray([builder.row(row, row.demand_date) for row in eligible], dtype=float)
    y = np.asarray([row.share for row in eligible], dtype=float)
    model = XGBRegressor(
        **DAYPART_XGB_PARAMETERS, tree_method="hist", random_state=42, n_jobs=4,
    )
    model.fit(x, y, verbose=False)
    model.save_model(path)
    return {"observations": len(eligible), "parameters": DAYPART_XGB_PARAMETERS}


def predict_dayparts(
    connection: Any,
    training_start: date,
    origin: date,
    dates: list[date],
    daily_xgb: np.ndarray,
    model_path: Path,
) -> list[dict[str, Any]]:
    from xgboost import XGBRegressor

    history = load_training_dayparts(connection)
    future = load_future_dayparts(connection, dates)
    expected = len(dates) * len(DAYPARTS)
    if len(future) != expected:
        raise ValueError(f"Forventede {expected} daypart-rækker, fandt {len(future)}")
    builder = DaypartFeatureBuilder(training_start).fit(history)
    x = np.asarray([builder.row(row, origin) for row in future], dtype=float)
    model = XGBRegressor(**DAYPART_XGB_PARAMETERS)
    model.load_model(model_path)
    raw = np.maximum(0.001, model.predict(x))
    result = []
    for index, current in enumerate(dates):
        start = index * 4
        shares = raw[start:start + 4]
        shares = shares / shares.sum()
        for part, share in zip(DAYPARTS, shares, strict=True):
            result.append({
                "date": current.isoformat(), "daypart": part,
                "share": float(share),
                "predicted_net_sales": float(daily_xgb[index] * share),
            })
    return result
