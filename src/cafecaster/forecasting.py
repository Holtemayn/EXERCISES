from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, timedelta
import json
import math
from pathlib import Path
import random
from statistics import median
from typing import Any, Iterable, Protocol

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge


DEFAULT_DROPPED_FEATURES = (
    "intercept",
    "is_school_holiday",
    "is_day_off",
    "temperature_mean",
    "rainy_hours",
)


@dataclass(frozen=True)
class DailyDemand:
    demand_date: date
    net_sales: float
    is_public_holiday: bool = False
    is_observance: bool = False
    is_day_off: bool = False
    is_school_holiday: bool = False
    is_before_public_holiday: bool = False
    is_after_public_holiday: bool = False
    temperature_mean: float | None = None
    temperature_max: float | None = None
    precipitation_sum: float | None = None
    sunshine_hours: float | None = None
    rainy_hours: float | None = None
    wind_speed_mean: float | None = None


@dataclass(frozen=True)
class BacktestConfig:
    horizon_days: int = 16
    step_days: int = 28
    min_train_days: int = 365
    max_folds: int = 12
    annual_fourier_order: int = 2
    staffing_target: float = 800.0


@dataclass(frozen=True)
class Fold:
    fold_number: int
    origin: date
    train: tuple[DailyDemand, ...]
    test: tuple[DailyDemand, ...]


@dataclass(frozen=True)
class FoldMetrics:
    model: str
    fold_number: int
    origin: date
    observations: int
    wape: float
    mae: float
    bias: float
    staffing_hours_mae: float


@dataclass(frozen=True)
class BacktestResult:
    config: BacktestConfig
    folds: tuple[FoldMetrics, ...]
    predictions: tuple[dict[str, Any], ...]
    model_specs: tuple[dict[str, Any], ...]

    def summary(self) -> list[dict[str, Any]]:
        models = sorted({row.model for row in self.folds})
        result: list[dict[str, Any]] = []
        for model in models:
            predictions = [row for row in self.predictions if row["model"] == model]
            actual = np.asarray([row["actual"] for row in predictions], dtype=float)
            predicted = np.asarray([row["predicted"] for row in predictions], dtype=float)
            result.append({
                "model": model,
                "folds": sum(row.model == model for row in self.folds),
                "observations": len(predictions),
                **metrics(actual, predicted, self.config.staffing_target),
            })
        return sorted(result, key=lambda row: row["wape"])

    def to_dict(self) -> dict[str, Any]:
        return {
            "config": asdict(self.config),
            "models": self.model_specs,
            "summary": self.summary(),
            "folds": [
                {**asdict(row), "origin": row.origin.isoformat()} for row in self.folds
            ],
            "predictions": self.predictions,
        }

    def write_json(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


class ForecastModel(Protocol):
    name: str

    def fit(self, rows: tuple[DailyDemand, ...], origin: date) -> None: ...

    def predict(self, rows: tuple[DailyDemand, ...]) -> np.ndarray: ...

    def parameters(self) -> dict[str, Any]: ...


def load_daily_demand(connection: Any) -> list[DailyDemand]:
    """Load usable daily targets while isolating venue-specific business events.

    Calendar holidays and observances stay in the dataset so their effects can be
    estimated. Business events marked for baseline exclusion remain isolated.
    """
    rows = connection.execute("""
        SELECT
            q.sale_date,
            q.cleaned_net_sales,
            COALESCE(c.is_public_holiday, FALSE),
            COALESCE(c.is_observance, FALSE),
            COALESCE(c.is_day_off, FALSE),
            COALESCE(c.is_school_holiday, FALSE),
            EXISTS (
                SELECT 1 FROM calendar_daily AS next_calendar
                WHERE next_calendar.event_date = q.sale_date + INTERVAL 1 DAY
                  AND (next_calendar.is_public_holiday OR next_calendar.is_day_off)
            ),
            EXISTS (
                SELECT 1 FROM calendar_daily AS previous_calendar
                WHERE previous_calendar.event_date = q.sale_date - INTERVAL 1 DAY
                  AND (previous_calendar.is_public_holiday OR previous_calendar.is_day_off)
            ),
            w.temperature_mean,
            w.temperature_max,
            w.precipitation_sum,
            w.sunshine_hours,
            w.rainy_hours,
            w.wind_speed_mean
        FROM training_day_quality AS q
        LEFT JOIN calendar_daily AS c ON c.event_date = q.sale_date
        LEFT JOIN weather_observed_daily AS w ON w.weather_date = q.sale_date
        WHERE NOT q.is_zero_day
          AND NOT q.is_low_day
          AND NOT EXISTS (
              SELECT 1 FROM business_events AS b
              WHERE b.event_date = q.sale_date AND b.exclude_from_baseline
          )
        ORDER BY q.sale_date
    """).fetchall()
    return [DailyDemand(
        demand_date=row[0],
        net_sales=float(row[1]),
        is_public_holiday=bool(row[2]),
        is_observance=bool(row[3]),
        is_day_off=bool(row[4]),
        is_school_holiday=bool(row[5]),
        is_before_public_holiday=bool(row[6]),
        is_after_public_holiday=bool(row[7]),
        temperature_mean=row[8],
        temperature_max=row[9],
        precipitation_sum=row[10],
        sunshine_hours=row[11],
        rainy_hours=row[12],
        wind_speed_mean=row[13],
    ) for row in rows]


def make_folds(rows: Iterable[DailyDemand], config: BacktestConfig) -> list[Fold]:
    ordered = tuple(sorted(rows, key=lambda row: row.demand_date))
    if not ordered:
        return []
    first_origin = ordered[0].demand_date + timedelta(days=config.min_train_days)
    last_origin = ordered[-1].demand_date - timedelta(days=config.horizon_days - 1)
    origins: list[date] = []
    origin = first_origin
    while origin <= last_origin:
        origins.append(origin)
        origin += timedelta(days=config.step_days)
    if config.max_folds > 0:
        origins = origins[-config.max_folds:]

    return folds_for_origins(ordered, origins, config.horizon_days)


def folds_for_origins(
    rows: Iterable[DailyDemand], origins: Iterable[date], horizon_days: int
) -> list[Fold]:
    ordered = tuple(sorted(rows, key=lambda row: row.demand_date))
    folds: list[Fold] = []
    for origin in origins:
        train = tuple(row for row in ordered if row.demand_date < origin)
        end = origin + timedelta(days=horizon_days)
        test = tuple(row for row in ordered if origin <= row.demand_date < end)
        if len(train) >= 30 and test:
            folds.append(Fold(len(folds) + 1, origin, train, test))
    return folds


def latest_holdout_folds(
    rows: Iterable[DailyDemand],
    *,
    holdout_days: int = 84,
    horizon_days: int = 16,
) -> list[Fold]:
    ordered = tuple(sorted(rows, key=lambda row: row.demand_date))
    last_date = ordered[-1].demand_date
    first_origin = last_date - timedelta(days=holdout_days - 1)
    origins: list[date] = []
    origin = first_origin
    while origin <= last_date:
        origins.append(origin)
        origin += timedelta(days=horizon_days)
    return folds_for_origins(ordered, origins, horizon_days)


def random_origin_folds(
    rows: Iterable[DailyDemand],
    *,
    count: int = 8,
    horizon_days: int = 16,
    min_train_days: int = 365,
    exclude_latest_days: int = 84,
    seed: int = 42,
) -> list[Fold]:
    """Sample historical origins without ever shuffling future rows into training."""
    ordered = tuple(sorted(rows, key=lambda row: row.demand_date))
    first = ordered[0].demand_date + timedelta(days=min_train_days)
    last = ordered[-1].demand_date - timedelta(
        days=exclude_latest_days + horizon_days - 1
    )
    candidates: list[date] = []
    origin = first
    while origin <= last:
        candidates.append(origin)
        origin += timedelta(days=7)
    chosen = sorted(random.Random(seed).sample(candidates, min(count, len(candidates))))
    return folds_for_origins(ordered, chosen, horizon_days)


class FeatureBuilder:
    def __init__(
        self,
        annual_fourier_order: int = 2,
        history: bool = False,
        weather: bool = False,
        drop_features: Iterable[str] = (),
    ) -> None:
        self.annual_fourier_order = annual_fourier_order
        self.history = history
        self.weather = weather
        self.drop_features = frozenset(drop_features)
        self.start_date: date | None = None
        self.history_rows: tuple[DailyDemand, ...] = ()
        self.by_date: dict[date, float] = {}

    def fit(self, rows: tuple[DailyDemand, ...]) -> "FeatureBuilder":
        self.history_rows = tuple(sorted(rows, key=lambda row: row.demand_date))
        self.start_date = self.history_rows[0].demand_date
        self.by_date = {row.demand_date: row.net_sales for row in self.history_rows}
        return self

    def transform(
        self,
        rows: tuple[DailyDemand, ...],
        origins: tuple[date, ...] | None = None,
    ) -> np.ndarray:
        if self.start_date is None:
            raise RuntimeError("FeatureBuilder must be fitted before transform")
        origins = origins or tuple(row.demand_date for row in rows)
        if len(origins) != len(rows):
            raise ValueError("Every feature row must have one forecast origin")
        matrix = np.asarray(
            [self._row(row, origin) for row, origin in zip(rows, origins, strict=True)],
            dtype=float,
        )
        if self.drop_features:
            all_names = self._all_feature_names()
            keep = [
                index for index, name in enumerate(all_names)
                if name not in self.drop_features
            ]
            matrix = matrix[:, keep]
        return matrix

    def _row(self, row: DailyDemand, origin: date) -> list[float]:
        day_index = (row.demand_date - self.start_date).days
        weekday = row.demand_date.weekday()
        iso_week = row.demand_date.isocalendar().week
        easter = easter_sunday(row.demand_date.year)
        values = [
            1.0,
            float(day_index),
            *[1.0 if weekday == candidate else 0.0 for candidate in range(7)],
            float(row.is_public_holiday),
            float(row.is_observance),
            float(row.is_day_off),
            float(row.is_school_holiday),
            float(row.is_before_public_holiday),
            float(row.is_after_public_holiday),
            float(row.demand_date.day <= 3),
            float(row.demand_date.day >= 28),
            float(iso_week == 7),
            float(easter - timedelta(days=7) <= row.demand_date <= easter + timedelta(days=1)),
            float(27 <= iso_week <= 32),
            float(iso_week == 42),
            float(
                (row.demand_date.month == 12 and row.demand_date.day >= 20)
                or (row.demand_date.month == 1 and row.demand_date.day <= 5)
            ),
            float((row.demand_date - origin).days + 1),
        ]
        for order in range(1, self.annual_fourier_order + 1):
            angle = 2 * math.pi * order * day_index / 365.25
            values.extend((math.sin(angle), math.cos(angle)))
        if self.history:
            values.extend(self._history_features(row.demand_date, weekday, origin))
        if self.weather:
            values.extend(
                math.nan if value is None else float(value)
                for value in (
                    row.temperature_mean,
                    row.temperature_max,
                    row.precipitation_sum,
                    row.sunshine_hours,
                    row.rainy_hours,
                    row.wind_speed_mean,
                )
            )
        return values

    def _history_features(self, target: date, weekday: int, origin: date) -> list[float]:
        def lag(days: int) -> float:
            lag_date = target - timedelta(days=days)
            return self.by_date.get(lag_date, math.nan) if lag_date < origin else math.nan

        lags = [lag(days) for days in (1, 2, 7, 14, 21, 28, 35, 364)]
        comparable = [
            row.net_sales for row in self.history_rows
            if row.demand_date < origin and row.demand_date.weekday() == weekday
        ][-8:]
        comparable_four = comparable[-4:]
        previous_comparable_four = comparable[-8:-4]
        recent = [
            row.net_sales for row in self.history_rows
            if origin - timedelta(days=28) <= row.demand_date < origin
        ]
        previous = [
            row.net_sales for row in self.history_rows
            if origin - timedelta(days=56) <= row.demand_date < origin - timedelta(days=28)
        ]
        trend = (
            median(recent) / median(previous)
            if recent and previous and median(previous) else math.nan
        )
        weekday_trend = (
            median(comparable_four) / median(previous_comparable_four)
            if len(comparable_four) == 4
            and len(previous_comparable_four) == 4
            and median(previous_comparable_four)
            else math.nan
        )
        return [
            *lags,
            median(comparable_four) if comparable_four else math.nan,
            float(np.mean(comparable_four)) if comparable_four else math.nan,
            median(comparable) if comparable else math.nan,
            float(np.mean(comparable)) if comparable else math.nan,
            median(recent) if recent else math.nan,
            max(0.75, min(1.25, trend)) if not math.isnan(trend) else math.nan,
            max(0.75, min(1.25, weekday_trend))
            if not math.isnan(weekday_trend) else math.nan,
        ]

    def feature_names(self) -> list[str]:
        return [
            name for name in self._all_feature_names()
            if name not in self.drop_features
        ]

    def _all_feature_names(self) -> list[str]:
        names = [
            "intercept", "trend_days",
            *[f"weekday_{weekday}" for weekday in range(7)],
            "is_public_holiday", "is_observance", "is_day_off",
            "is_school_holiday", "is_before_public_holiday",
            "is_after_public_holiday", "is_month_start", "is_month_end",
            "is_winter_vacation", "is_easter_vacation", "is_summer_vacation",
            "is_autumn_vacation", "is_christmas_vacation",
            "horizon",
        ]
        for order in range(1, self.annual_fourier_order + 1):
            names.extend((f"annual_sin_{order}", f"annual_cos_{order}"))
        if self.history:
            names.extend((
                "lag_1", "lag_2", "lag_7", "lag_14", "lag_21", "lag_28",
                "lag_35", "lag_364", "weekday_median_4", "weekday_mean_4",
                "weekday_median_8", "weekday_mean_8", "recent_median_28",
                "recent_trend_ratio", "weekday_trend_ratio_4v4",
            ))
        if self.weather:
            names.extend((
                "temperature_mean", "temperature_max", "precipitation_sum",
                "sunshine_hours", "rainy_hours", "wind_speed_mean",
            ))
        return names


def easter_sunday(year: int) -> date:
    """Return Gregorian Easter Sunday using the Meeus/Jones/Butcher algorithm."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    length = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * length) // 451
    month = (h + length - 7 * m + 114) // 31
    day = (h + length - 7 * m + 114) % 31 + 1
    return date(year, month, day)


class SeasonalMedianTrend:
    name = "seasonal_median_trend"

    def __init__(self, weekdays: int = 8) -> None:
        self.weekdays = weekdays
        self.rows: tuple[DailyDemand, ...] = ()

    def fit(self, rows: tuple[DailyDemand, ...], origin: date) -> None:
        self.rows = tuple(sorted(rows, key=lambda row: row.demand_date))

    def predict(self, rows: tuple[DailyDemand, ...]) -> np.ndarray:
        recent = [row.net_sales for row in self.rows[-56:]]
        previous = [row.net_sales for row in self.rows[-112:-56]]
        trend = median(recent) / median(previous) if recent and previous else 1.0
        trend = max(0.85, min(1.15, trend))
        result = []
        for target in rows:
            matches = [
                row.net_sales for row in self.rows
                if row.demand_date.weekday() == target.demand_date.weekday()
            ][-self.weekdays:]
            base = median(matches) if matches else median(recent)
            result.append(max(0.0, base * trend))
        return np.asarray(result, dtype=float)

    def parameters(self) -> dict[str, Any]:
        return {"model": self.name, "weekdays": self.weekdays, "weather": False}


class CalendarTrendRidge:
    name = "calendar_trend_ridge"

    def __init__(self, annual_fourier_order: int = 2, alpha: float = 10.0) -> None:
        self.annual_fourier_order = annual_fourier_order
        self.alpha = alpha
        self.features = FeatureBuilder(
            annual_fourier_order,
            history=False,
            drop_features=DEFAULT_DROPPED_FEATURES,
        )
        self.model = Ridge(alpha=alpha)

    def fit(self, rows: tuple[DailyDemand, ...], origin: date) -> None:
        x = self.features.fit(rows).transform(rows)
        y = np.asarray([row.net_sales for row in rows], dtype=float)
        self.model.fit(x, y)

    def predict(self, rows: tuple[DailyDemand, ...]) -> np.ndarray:
        return np.maximum(0.0, self.model.predict(self.features.transform(rows)))

    def parameters(self) -> dict[str, Any]:
        return {
            "model": self.name,
            "annual_fourier_order": self.annual_fourier_order,
            "alpha": self.alpha,
            "weather": False,
        }


class HGBDemandModel:
    name = "hgb"

    def __init__(
        self,
        annual_fourier_order: int = 2,
        learning_rate: float = 0.05,
        max_iter: int = 250,
        max_leaf_nodes: int = 15,
        min_samples_leaf: int = 20,
        l2_regularization: float = 1.0,
        weather: bool = False,
        prediction_length: int = 16,
        loss: str = "squared_error",
        drop_features: Iterable[str] | None = None,
    ) -> None:
        drop_features = (
            DEFAULT_DROPPED_FEATURES if drop_features is None else tuple(drop_features)
        )
        self.name = "hgb_weather" if weather else "hgb"
        self.annual_fourier_order = annual_fourier_order
        self.hyperparameters = {
            "learning_rate": learning_rate,
            "max_iter": max_iter,
            "max_leaf_nodes": max_leaf_nodes,
            "min_samples_leaf": min_samples_leaf,
            "l2_regularization": l2_regularization,
            "weather": weather,
            "prediction_length": prediction_length,
            "loss": loss,
            "drop_features": sorted(drop_features),
        }
        self.features = FeatureBuilder(
            annual_fourier_order,
            history=True,
            weather=weather,
            drop_features=drop_features,
        )
        self.model = HistGradientBoostingRegressor(
            loss=loss,
            learning_rate=learning_rate,
            max_iter=max_iter,
            max_leaf_nodes=max_leaf_nodes,
            min_samples_leaf=min_samples_leaf,
            l2_regularization=l2_regularization,
            random_state=42,
        )
        self.prediction_length = prediction_length
        self.origin: date | None = None

    def fit(self, rows: tuple[DailyDemand, ...], origin: date) -> None:
        self.origin = origin
        self.features.fit(rows)
        x, y = direct_training_matrix(self.features, rows, self.prediction_length)
        self.model.fit(x, y)

    def predict(self, rows: tuple[DailyDemand, ...]) -> np.ndarray:
        if self.origin is None:
            raise RuntimeError("Model must be fitted before prediction")
        origins = tuple(self.origin for _ in rows)
        return np.maximum(
            0.0, self.model.predict(self.features.transform(rows, origins))
        )

    def parameters(self) -> dict[str, Any]:
        return {
            "model": self.name,
            "annual_fourier_order": self.annual_fourier_order,
            **self.hyperparameters,
            "weather_source": "observed_oracle" if self.hyperparameters["weather"] else None,
        }


class XGBDemandModel:
    name = "xgb"

    def __init__(
        self,
        annual_fourier_order: int = 4,
        weather: bool = False,
        prediction_length: int = 16,
        objective: str = "reg:absoluteerror",
        learning_rate: float = 0.03,
        n_estimators: int = 600,
        max_depth: int = 3,
        min_child_weight: float = 10.0,
        subsample: float = 0.8,
        colsample_bytree: float = 0.8,
        reg_alpha: float = 1.0,
        reg_lambda: float = 10.0,
        n_jobs: int = 1,
        target_weekday: int | None = None,
        drop_features: Iterable[str] | None = None,
    ) -> None:
        from xgboost import XGBRegressor

        drop_features = (
            DEFAULT_DROPPED_FEATURES if drop_features is None else tuple(drop_features)
        )
        self.name = "xgb_weather" if weather else "xgb"
        self.annual_fourier_order = annual_fourier_order
        self.prediction_length = prediction_length
        self.origin: date | None = None
        self.features = FeatureBuilder(
            annual_fourier_order,
            history=True,
            weather=weather,
            drop_features=drop_features,
        )
        self.hyperparameters = {
            "weather": weather,
            "prediction_length": prediction_length,
            "objective": objective,
            "learning_rate": learning_rate,
            "n_estimators": n_estimators,
            "max_depth": max_depth,
            "min_child_weight": min_child_weight,
            "subsample": subsample,
            "colsample_bytree": colsample_bytree,
            "reg_alpha": reg_alpha,
            "reg_lambda": reg_lambda,
            "n_jobs": n_jobs,
            "target_weekday": target_weekday,
            "drop_features": sorted(drop_features),
        }
        self.model = XGBRegressor(
            objective=objective,
            learning_rate=learning_rate,
            n_estimators=n_estimators,
            max_depth=max_depth,
            min_child_weight=min_child_weight,
            subsample=subsample,
            colsample_bytree=colsample_bytree,
            reg_alpha=reg_alpha,
            reg_lambda=reg_lambda,
            tree_method="hist",
            random_state=42,
            n_jobs=n_jobs,
        )
        self.target_weekday = target_weekday

    def fit(self, rows: tuple[DailyDemand, ...], origin: date) -> None:
        self.origin = origin
        self.features.fit(rows)
        x, y = direct_training_matrix(
            self.features, rows, self.prediction_length, self.target_weekday
        )
        self.model.fit(x, y, verbose=False)

    def predict(self, rows: tuple[DailyDemand, ...]) -> np.ndarray:
        if self.origin is None:
            raise RuntimeError("Model must be fitted before prediction")
        origins = tuple(self.origin for _ in rows)
        return np.maximum(
            0.0, self.model.predict(self.features.transform(rows, origins))
        )

    def parameters(self) -> dict[str, Any]:
        return {
            "model": self.name,
            "annual_fourier_order": self.annual_fourier_order,
            **self.hyperparameters,
            "weather_source": "observed_oracle" if self.hyperparameters["weather"] else None,
        }


class WeekdayXGBModel:
    name = "xgb_weekday_weather"

    def __init__(
        self,
        annual_fourier_order: int = 4,
        weather: bool = True,
        prediction_length: int = 16,
        **parameters: Any,
    ) -> None:
        self.weather = weather
        self.models = [
            XGBDemandModel(
                annual_fourier_order,
                weather=weather,
                prediction_length=prediction_length,
                target_weekday=weekday,
                **parameters,
            )
            for weekday in range(7)
        ]
        self.name = "xgb_weekday_weather" if weather else "xgb_weekday"

    def fit(self, rows: tuple[DailyDemand, ...], origin: date) -> None:
        for model in self.models:
            model.fit(rows, origin)

    def predict(self, rows: tuple[DailyDemand, ...]) -> np.ndarray:
        predictions = np.empty(len(rows), dtype=float)
        for weekday, model in enumerate(self.models):
            indexes = [
                index for index, row in enumerate(rows)
                if row.demand_date.weekday() == weekday
            ]
            if not indexes:
                continue
            subset = tuple(rows[index] for index in indexes)
            estimates = model.predict(subset)
            for index, estimate in zip(indexes, estimates, strict=True):
                predictions[index] = estimate
        return predictions

    def parameters(self) -> dict[str, Any]:
        return {
            "model": self.name,
            "strategy": "one_model_per_weekday",
            "weather_source": "observed_oracle" if self.weather else None,
            "base_model": self.models[0].parameters(),
        }


class TrainingWindowModel:
    def __init__(self, model: ForecastModel, window_days: int | None) -> None:
        self.model = model
        self.window_days = window_days
        suffix = "all" if window_days is None else f"{window_days}d"
        self.name = f"{model.name}_{suffix}"

    def fit(self, rows: tuple[DailyDemand, ...], origin: date) -> None:
        selected = rows
        if self.window_days is not None:
            start = origin - timedelta(days=self.window_days)
            selected = tuple(row for row in rows if row.demand_date >= start)
        self.model.fit(selected, origin)

    def predict(self, rows: tuple[DailyDemand, ...]) -> np.ndarray:
        return self.model.predict(rows)

    def parameters(self) -> dict[str, Any]:
        return {
            "model": self.name,
            "training_window_days": self.window_days,
            "base_model": self.model.parameters(),
        }


def direct_training_matrix(
    features: FeatureBuilder,
    rows: tuple[DailyDemand, ...],
    prediction_length: int,
    target_weekday: int | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    targets: list[DailyDemand] = []
    origins: list[date] = []
    warmup = rows[0].demand_date + timedelta(days=90)
    for row in rows:
        if target_weekday is not None and row.demand_date.weekday() != target_weekday:
            continue
        for horizon in range(1, prediction_length + 1):
            simulated_origin = row.demand_date - timedelta(days=horizon - 1)
            if simulated_origin >= warmup:
                targets.append(row)
                origins.append(simulated_origin)
    target_rows = tuple(targets)
    x = features.transform(target_rows, tuple(origins))
    y = np.asarray([row.net_sales for row in target_rows], dtype=float)
    return x, y


def build_models(
    names: Iterable[str],
    annual_fourier_order: int,
    *,
    hgb_parameters: dict[str, Any] | None = None,
    xgb_parameters: dict[str, Any] | None = None,
) -> list[ForecastModel]:
    hgb_parameters = hgb_parameters or {}
    xgb_parameters = xgb_parameters or {}
    factories = {
        "seasonal_median": lambda: SeasonalMedianTrend(),
        "calendar_trend": lambda: CalendarTrendRidge(annual_fourier_order),
        "hgb": lambda: HGBDemandModel(annual_fourier_order, **hgb_parameters),
        "hgb_weather": lambda: HGBDemandModel(
            annual_fourier_order, weather=True, **hgb_parameters
        ),
        "xgb": lambda: XGBDemandModel(annual_fourier_order, **xgb_parameters),
        "xgb_weather": lambda: XGBDemandModel(
            annual_fourier_order, weather=True, **xgb_parameters
        ),
        "xgb_weekday": lambda: WeekdayXGBModel(
            annual_fourier_order, weather=False, **xgb_parameters
        ),
        "xgb_weekday_weather": lambda: WeekdayXGBModel(
            annual_fourier_order, weather=True, **xgb_parameters
        ),
    }
    models = []
    for name in names:
        if name not in factories:
            raise ValueError(f"Unknown forecast model: {name}")
        models.append(factories[name]())
    return models


def metrics(actual: np.ndarray, predicted: np.ndarray, staffing_target: float) -> dict[str, float]:
    error = predicted - actual
    absolute = np.abs(error)
    denominator = float(np.abs(actual).sum())
    return {
        "wape": float(absolute.sum() / denominator) if denominator else math.nan,
        "mae": float(absolute.mean()) if len(actual) else math.nan,
        "bias": float(error.sum() / denominator) if denominator else math.nan,
        "staffing_hours_mae": float((absolute / staffing_target).mean())
        if len(actual) and staffing_target else math.nan,
    }


def backtest(
    rows: Iterable[DailyDemand],
    models: Iterable[ForecastModel],
    config: BacktestConfig,
) -> BacktestResult:
    models = tuple(models)
    folds = make_folds(rows, config)
    return backtest_folds(folds, models, config)


def backtest_folds(
    folds: Iterable[Fold],
    models: Iterable[ForecastModel],
    config: BacktestConfig,
) -> BacktestResult:
    models = tuple(models)
    fold_metrics: list[FoldMetrics] = []
    predictions: list[dict[str, Any]] = []
    folds = tuple(folds)
    if not folds:
        raise ValueError("Not enough observations to construct a backtest fold")
    for fold in folds:
        for model in models:
            model.fit(fold.train, fold.origin)
            predicted = model.predict(fold.test)
            actual = np.asarray([row.net_sales for row in fold.test], dtype=float)
            values = metrics(actual, predicted, config.staffing_target)
            fold_metrics.append(FoldMetrics(
                model.name, fold.fold_number, fold.origin, len(actual), **values
            ))
            for row, estimate in zip(fold.test, predicted, strict=True):
                predictions.append({
                    "model": model.name,
                    "fold": fold.fold_number,
                    "origin": fold.origin.isoformat(),
                    "target_date": row.demand_date.isoformat(),
                    "horizon": (row.demand_date - fold.origin).days + 1,
                    "actual": row.net_sales,
                    "predicted": float(estimate),
                    "is_public_holiday": row.is_public_holiday,
                    "is_observance": row.is_observance,
                    "is_day_off": row.is_day_off,
                    "is_school_holiday": row.is_school_holiday,
                })
    return BacktestResult(
        config,
        tuple(fold_metrics),
        tuple(predictions),
        tuple(model.parameters() for model in models),
    )
