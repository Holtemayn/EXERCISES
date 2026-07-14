from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import math
from typing import Any, Iterable

import numpy as np
from sklearn.linear_model import Ridge

from .forecasting import DailyDemand


CALENDAR_FIELDS = (
    "is_public_holiday",
    "is_observance",
    "is_day_off",
    "is_school_holiday",
    "is_before_public_holiday",
    "is_after_public_holiday",
)


@dataclass(frozen=True)
class _StructuralFit:
    baseline: Ridge
    trend: Ridge
    center_date: date
    annual_fourier_order: int


def _annual_fourier(value: date, order: int) -> list[float]:
    day = value.timetuple().tm_yday - 1
    result: list[float] = []
    for harmonic in range(1, order + 1):
        angle = 2.0 * math.pi * harmonic * day / 365.25
        result.extend((math.sin(angle), math.cos(angle)))
    return result


def _baseline_matrix(
    rows: Iterable[DailyDemand], annual_fourier_order: int
) -> np.ndarray:
    values = []
    for row in rows:
        weekday = row.demand_date.weekday()
        values.append([
            *[1.0 if weekday == candidate else 0.0 for candidate in range(7)],
            *_annual_fourier(row.demand_date, annual_fourier_order),
            *[float(getattr(row, field)) for field in CALENDAR_FIELDS],
        ])
    return np.asarray(values, dtype=float)


def _trend_matrix(rows: Iterable[DailyDemand], center_date: date) -> np.ndarray:
    values = []
    for row in rows:
        years = (row.demand_date - center_date).days / 365.25
        weekday = row.demand_date.weekday()
        values.append([
            years if weekday == candidate else 0.0 for candidate in range(7)
        ])
    return np.asarray(values, dtype=float)


def _fit_structural(
    rows: tuple[DailyDemand, ...],
    *,
    annual_fourier_order: int,
    baseline_alpha: float,
    trend_alpha: float,
) -> _StructuralFit:
    if not rows:
        raise ValueError("Cannot fit a structural model without observations")
    ordered = tuple(sorted(rows, key=lambda row: row.demand_date))
    log_target = np.log(np.maximum(1.0, [row.net_sales for row in ordered]))
    baseline = Ridge(alpha=baseline_alpha)
    baseline_x = _baseline_matrix(ordered, annual_fourier_order)
    baseline.fit(baseline_x, log_target)

    center_date = ordered[len(ordered) // 2].demand_date
    trend = Ridge(alpha=trend_alpha, fit_intercept=False)
    trend_x = _trend_matrix(ordered, center_date)
    trend.fit(trend_x, log_target - baseline.predict(baseline_x))
    return _StructuralFit(baseline, trend, center_date, annual_fourier_order)


def _predict_structural_log(
    fitted: _StructuralFit, rows: tuple[DailyDemand, ...]
) -> np.ndarray:
    baseline = fitted.baseline.predict(
        _baseline_matrix(rows, fitted.annual_fourier_order)
    )
    trend = fitted.trend.predict(_trend_matrix(rows, fitted.center_date))
    return baseline + trend


class MultiplicativeWeatherModel:
    """Separate level/calendar, weekday trend and weather effects on log sales.

    The structural model learns weekday, annual seasonality and calendar effects,
    followed by one linear growth slope per weekday. XGBoost only sees weather,
    weekday and within-year seasonality and is trained on cross-fitted structural
    residuals inside the outer training window. Exponentiation makes the components
    multiplicative.
    """

    name = "multiplicative_weather_xgb"

    def __init__(
        self,
        annual_fourier_order: int = 3,
        baseline_alpha: float = 5.0,
        trend_alpha: float = 2.0,
        weather_learning_rate: float = 0.03,
        weather_estimators: int = 500,
        weather_max_depth: int = 2,
        weather_min_child_weight: float = 12.0,
        weather_reg_alpha: float = 2.0,
        weather_reg_lambda: float = 25.0,
        weather_factor_bounds: tuple[float, float] = (0.7, 1.5),
        weather_crossfit_folds: int = 5,
        n_jobs: int = 1,
    ) -> None:
        from xgboost import XGBRegressor

        self.annual_fourier_order = annual_fourier_order
        self.baseline_alpha = baseline_alpha
        self.trend_alpha = trend_alpha
        self.weather_factor_bounds = weather_factor_bounds
        self.weather_crossfit_folds = weather_crossfit_folds
        self.structural: _StructuralFit | None = None
        self.calibration_factor = 1.0
        self.weather_model = XGBRegressor(
            objective="reg:squarederror",
            learning_rate=weather_learning_rate,
            n_estimators=weather_estimators,
            max_depth=weather_max_depth,
            min_child_weight=weather_min_child_weight,
            subsample=0.8,
            colsample_bytree=0.9,
            reg_alpha=weather_reg_alpha,
            reg_lambda=weather_reg_lambda,
            tree_method="hist",
            random_state=42,
            n_jobs=n_jobs,
        )
        self.hyperparameters = {
            "annual_fourier_order": annual_fourier_order,
            "baseline_alpha": baseline_alpha,
            "trend_alpha": trend_alpha,
            "weather_learning_rate": weather_learning_rate,
            "weather_estimators": weather_estimators,
            "weather_max_depth": weather_max_depth,
            "weather_min_child_weight": weather_min_child_weight,
            "weather_reg_alpha": weather_reg_alpha,
            "weather_reg_lambda": weather_reg_lambda,
            "weather_factor_bounds": list(weather_factor_bounds),
            "weather_crossfit_folds": weather_crossfit_folds,
            "n_jobs": n_jobs,
        }

    def fit(self, rows: tuple[DailyDemand, ...], origin: date) -> None:
        del origin
        ordered = tuple(sorted(rows, key=lambda row: row.demand_date))
        self.structural = self._fit_structural(ordered)
        weather_rows, weather_residuals = self._oof_weather_targets(ordered)
        self.weather_model.fit(self._weather_matrix(weather_rows), weather_residuals)

        fitted_log = _predict_structural_log(self.structural, ordered)
        fitted_log += self._bounded_weather_log(ordered)
        actual = np.asarray([row.net_sales for row in ordered], dtype=float)
        raw = np.exp(fitted_log)
        valid = raw > 0
        self.calibration_factor = float(np.mean(actual[valid] / raw[valid]))
        self.calibration_factor = float(np.clip(self.calibration_factor, 0.8, 1.25))

    def _fit_structural(self, rows: tuple[DailyDemand, ...]) -> _StructuralFit:
        return _fit_structural(
            rows,
            annual_fourier_order=self.annual_fourier_order,
            baseline_alpha=self.baseline_alpha,
            trend_alpha=self.trend_alpha,
        )

    def _oof_weather_targets(
        self, rows: tuple[DailyDemand, ...]
    ) -> tuple[tuple[DailyDemand, ...], np.ndarray]:
        residual_rows: list[DailyDemand] = []
        residuals: list[float] = []
        folds = max(2, min(self.weather_crossfit_folds, len(rows)))
        for fold in range(folds):
            train = tuple(row for index, row in enumerate(rows) if index % folds != fold)
            test = tuple(row for index, row in enumerate(rows) if index % folds == fold)
            if len(train) < 30 or not test:
                continue
            structural = self._fit_structural(train)
            predicted_log = _predict_structural_log(structural, test)
            actual_log = np.log(np.maximum(1.0, [row.net_sales for row in test]))
            for row, residual in zip(test, actual_log - predicted_log, strict=True):
                if self._has_weather(row):
                    residual_rows.append(row)
                    residuals.append(float(residual))

        if not residual_rows:
            structural_log = _predict_structural_log(self.structural, rows)  # type: ignore[arg-type]
            actual_log = np.log(np.maximum(1.0, [row.net_sales for row in rows]))
            for row, residual in zip(rows, actual_log - structural_log, strict=True):
                if self._has_weather(row):
                    residual_rows.append(row)
                    residuals.append(float(residual))
        if not residual_rows:
            raise ValueError("Weather model requires observations with weather data")
        return tuple(residual_rows), np.asarray(residuals, dtype=float)

    @staticmethod
    def _has_weather(row: DailyDemand) -> bool:
        return any(value is not None for value in (
            row.temperature_max,
            row.precipitation_sum,
            row.sunshine_hours,
            row.wind_speed_mean,
        ))

    def _weather_matrix(self, rows: tuple[DailyDemand, ...]) -> np.ndarray:
        values = []
        for row in rows:
            weekday = row.demand_date.weekday()
            values.append([
                *[1.0 if weekday == candidate else 0.0 for candidate in range(7)],
                *_annual_fourier(row.demand_date, self.annual_fourier_order),
                math.nan if row.temperature_max is None else row.temperature_max,
                math.nan if row.precipitation_sum is None else row.precipitation_sum,
                math.nan if row.sunshine_hours is None else row.sunshine_hours,
                math.nan if row.wind_speed_mean is None else row.wind_speed_mean,
            ])
        return np.asarray(values, dtype=float)

    def _bounded_weather_log(self, rows: tuple[DailyDemand, ...]) -> np.ndarray:
        log_factor = self.weather_model.predict(self._weather_matrix(rows))
        lower, upper = self.weather_factor_bounds
        return np.clip(log_factor, math.log(lower), math.log(upper))

    def predict(self, rows: tuple[DailyDemand, ...]) -> np.ndarray:
        components = self.predict_components(rows)
        return components["prediction"]

    def predict_components(
        self, rows: tuple[DailyDemand, ...]
    ) -> dict[str, np.ndarray]:
        if self.structural is None:
            raise RuntimeError("Model must be fitted before prediction")
        baseline_x = _baseline_matrix(rows, self.annual_fourier_order)
        coefficients = self.structural.baseline.coef_
        weekday_end = 7
        season_end = weekday_end + self.annual_fourier_order * 2
        level = np.full(len(rows), math.exp(float(self.structural.baseline.intercept_)))
        weekday = np.exp(baseline_x[:, :weekday_end] @ coefficients[:weekday_end])
        season = np.exp(
            baseline_x[:, weekday_end:season_end]
            @ coefficients[weekday_end:season_end]
        )
        calendar = np.exp(baseline_x[:, season_end:] @ coefficients[season_end:])
        trend = np.exp(
            self.structural.trend.predict(
                _trend_matrix(rows, self.structural.center_date)
            )
        )
        weather = np.exp(self._bounded_weather_log(rows))
        calibration = np.full(len(rows), self.calibration_factor)
        prediction = level * weekday * season * calendar * trend * weather * calibration
        return {
            "level": level,
            "weekday_factor": weekday,
            "season_factor": season,
            "calendar_factor": calendar,
            "year_trend_factor": trend,
            "weather_factor": weather,
            "calibration_factor": calibration,
            "prediction": np.maximum(0.0, prediction),
        }

    def weekday_annual_growth(self) -> dict[int, float]:
        if self.structural is None:
            raise RuntimeError("Model must be fitted before reading growth effects")
        return {
            weekday: float(math.exp(coefficient) - 1.0)
            for weekday, coefficient in enumerate(self.structural.trend.coef_)
        }

    def parameters(self) -> dict[str, Any]:
        return {
            "model": self.name,
            "strategy": "multiplicative_log_components",
            "components": [
                "weekday",
                "annual_season",
                "calendar",
                "weekday_specific_year_trend",
                "weather_xgb_oof_residual",
            ],
            "weather_source": "observed_oracle",
            **self.hyperparameters,
        }
