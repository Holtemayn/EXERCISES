from datetime import date, timedelta

from cafecaster.forecasting import DailyDemand
from cafecaster.summer_forecast import (
    SummerFeatureBuilder,
    every_fourth_day_holdout,
    is_summer_date,
    walk_forward_folds,
)


def test_summer_boundaries_and_explicit_growth_features() -> None:
    assert is_summer_date(date(2026, 4, 15))
    assert is_summer_date(date(2026, 9, 15))
    assert not is_summer_date(date(2026, 9, 16))
    rows = (DailyDemand(date(2025, 4, 15), 10_000),)
    names = SummerFeatureBuilder(history=True, weather=True).fit(rows).feature_names()
    assert {"year", "iso_week", "summer_day"} <= set(names)


def test_four_day_holdout_rotates_weekdays_and_preserves_time_order() -> None:
    start = date(2026, 4, 15)
    rows = [DailyDemand(start + timedelta(days=index), 10_000) for index in range(150)]
    selected = every_fourth_day_holdout(rows, count=14)
    assert len(selected) == 14
    assert [value.weekday() for value in selected[:8]] == [0, 4, 1, 5, 2, 6, 3, 0]
    folds = walk_forward_folds(rows, selected)
    assert all(max(row.demand_date for row in fold.train) < fold.origin for fold in folds)
    assert all(fold.test[0].demand_date == fold.origin for fold in folds)
