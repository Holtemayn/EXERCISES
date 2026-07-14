from __future__ import annotations

from datetime import date, timedelta
from typing import Iterable

import numpy as np

from cafecaster.forecasting import (
    DEFAULT_DROPPED_FEATURES,
    DailyDemand,
    FeatureBuilder,
    Fold,
    XGBDemandModel,
)


SUMMER_START = (4, 15)
SUMMER_END = (9, 15)
SUMMER_DROPPED_FEATURES = DEFAULT_DROPPED_FEATURES + (
    "annual_sin_1", "annual_cos_1", "annual_sin_2", "annual_cos_2",
    "annual_sin_3", "annual_cos_3", "annual_sin_4", "annual_cos_4",
    "is_winter_vacation", "is_easter_vacation", "is_autumn_vacation",
    "is_christmas_vacation", "is_month_start", "is_month_end",
)


def is_summer_date(value: date) -> bool:
    return SUMMER_START <= (value.month, value.day) <= SUMMER_END


def summer_day(value: date) -> int:
    return (value - date(value.year, *SUMMER_START)).days


class SummerFeatureBuilder(FeatureBuilder):
    """Feature builder for a Copenhagen summer specialist.

    Raw year is included because the venue has changed level between summers.
    The continuous global trend remains available because trees cannot reliably
    extrapolate an unseen future year from a categorical year split alone.
    """

    def _row(self, row: DailyDemand, origin: date) -> list[float]:
        values = super()._row(row, origin)
        values.extend((
            float(row.demand_date.year),
            float(row.demand_date.isocalendar().week),
            float(summer_day(row.demand_date)),
        ))
        return values

    def _all_feature_names(self) -> list[str]:
        return super()._all_feature_names() + [
            "year", "iso_week", "summer_day",
        ]


def summer_training_matrix(
    features: SummerFeatureBuilder,
    rows: tuple[DailyDemand, ...],
    prediction_length: int,
) -> tuple[np.ndarray, np.ndarray]:
    targets: list[DailyDemand] = []
    origins: list[date] = []
    warmup = rows[0].demand_date + timedelta(days=90)
    for row in rows:
        if not is_summer_date(row.demand_date):
            continue
        for horizon in range(1, prediction_length + 1):
            simulated_origin = row.demand_date - timedelta(days=horizon - 1)
            if simulated_origin >= warmup:
                targets.append(row)
                origins.append(simulated_origin)
    target_rows = tuple(targets)
    if not target_rows:
        raise ValueError("Summermodellen har ingen brugbare træningsdage")
    return (
        features.transform(target_rows, tuple(origins)),
        np.asarray([row.net_sales for row in target_rows], dtype=float),
    )


class SummerXGBDemandModel(XGBDemandModel):
    name = "xgb_summer_weather"

    def __init__(self, **parameters: object) -> None:
        annual_order = int(parameters.pop("annual_fourier_order", 4))
        drop_features = parameters.pop("drop_features", SUMMER_DROPPED_FEATURES)
        super().__init__(
            annual_fourier_order=annual_order,
            weather=True,
            drop_features=drop_features,
            **parameters,
        )
        self.name = "xgb_summer_weather"
        self.features = SummerFeatureBuilder(
            annual_fourier_order=annual_order,
            history=True,
            weather=True,
            drop_features=drop_features,
        )
        self.summer_training_days = 0

    def fit(self, rows: tuple[DailyDemand, ...], origin: date) -> None:
        ordered = tuple(sorted(rows, key=lambda row: row.demand_date))
        self.origin = origin
        self.features.fit(ordered)
        self.summer_training_days = sum(
            is_summer_date(row.demand_date) for row in ordered
        )
        x, y = summer_training_matrix(
            self.features, ordered, self.prediction_length
        )
        self.model.fit(x, y, verbose=False)

    def parameters(self) -> dict[str, object]:
        return {
            **super().parameters(),
            "model": self.name,
            "season_start": "04-15",
            "season_end": "09-15",
            "summer_training_days": self.summer_training_days,
            "explicit_growth_features": ["year", "trend_days"],
            "explicit_season_features": ["iso_week", "summer_day"],
        }


def every_fourth_day_holdout(
    rows: Iterable[DailyDemand], *, year: int = 2026, count: int = 14
) -> tuple[date, ...]:
    """Return the latest complete Monday-starting four-day sequence.

    With a four-day step, weekdays rotate Mon, Fri, Tue, Sat, Wed, Sun, Thu.
    Missing quality/event days invalidate a candidate so the result always has
    exactly ``count`` observed targets.
    """
    available = {
        row.demand_date for row in rows
        if row.demand_date.year == year and is_summer_date(row.demand_date)
    }
    if not available:
        raise ValueError(f"Ingen sommerobservationer for {year}")
    last = max(available)
    candidates = sorted(
        (value for value in available if value.weekday() == 0), reverse=True
    )
    for start in candidates:
        selected = tuple(start + timedelta(days=4 * index) for index in range(count))
        if selected[-1] <= last and all(value in available for value in selected):
            return selected
    raise ValueError("Kunne ikke finde en komplet fire-dages holdoutsekvens")


def walk_forward_folds(
    rows: Iterable[DailyDemand], target_dates: Iterable[date]
) -> list[Fold]:
    ordered = tuple(sorted(rows, key=lambda row: row.demand_date))
    by_date = {row.demand_date: row for row in ordered}
    folds = []
    for target in target_dates:
        folds.append(Fold(
            fold_number=len(folds) + 1,
            origin=target,
            train=tuple(row for row in ordered if row.demand_date < target),
            test=(by_date[target],),
        ))
    return folds
