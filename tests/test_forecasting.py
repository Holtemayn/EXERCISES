from datetime import date, timedelta

import numpy as np

from cafecaster.forecasting import (
    BacktestConfig,
    CalendarTrendRidge,
    DEFAULT_DROPPED_FEATURES,
    DailyDemand,
    FeatureBuilder,
    SeasonalMedianTrend,
    backtest,
    latest_holdout_folds,
    make_folds,
    random_origin_folds,
    easter_sunday,
)


def sample_rows(days: int = 500) -> list[DailyDemand]:
    start = date(2024, 1, 1)
    rows = []
    for offset in range(days):
        current = start + timedelta(days=offset)
        weekday = current.weekday()
        holiday = current.month == 12 and current.day == 25
        revenue = 10_000 + offset * 10 + weekday * 500 + (5_000 if holiday else 0)
        rows.append(DailyDemand(
            current, revenue, is_public_holiday=holiday, is_day_off=holiday
        ))
    return rows


def test_folds_respect_origin_and_calendar_horizon() -> None:
    folds = make_folds(sample_rows(), BacktestConfig(
        min_train_days=365, horizon_days=16, step_days=28, max_folds=2
    ))
    assert len(folds) == 2
    for fold in folds:
        assert all(row.demand_date < fold.origin for row in fold.train)
        assert all(
            fold.origin <= row.demand_date < fold.origin + timedelta(days=16)
            for row in fold.test
        )


def test_history_features_never_read_targets_inside_forecast_window() -> None:
    train = tuple(sample_rows(400))
    target_date = train[-1].demand_date + timedelta(days=8)
    target = (DailyDemand(target_date, 99_999),)
    builder = FeatureBuilder(history=True).fit(train)
    features = builder.transform(target)
    # lag 1 is the first history feature and lies after the training cutoff here.
    lag_1_index = builder.feature_names().index("lag_1")
    assert np.isnan(features[0, lag_1_index])


def test_models_run_through_shared_backtest_contract() -> None:
    rows = sample_rows()
    result = backtest(
        rows,
        [SeasonalMedianTrend(), CalendarTrendRidge()],
        BacktestConfig(min_train_days=365, horizon_days=16, max_folds=2),
    )
    assert {row["model"] for row in result.summary()} == {
        "seasonal_median_trend", "calendar_trend_ridge"
    }
    assert all(row["wape"] >= 0 for row in result.summary())
    assert result.to_dict()["models"][1]["annual_fourier_order"] == 2


def test_latest_and_random_holdouts_preserve_time_order() -> None:
    rows = sample_rows(700)
    latest = latest_holdout_folds(rows, holdout_days=84, horizon_days=16)
    random_folds = random_origin_folds(rows, count=5, seed=7)
    assert len(latest) == 6
    assert len(random_folds) == 5
    for fold in latest + random_folds:
        assert max(row.demand_date for row in fold.train) < fold.origin
        assert min(row.demand_date for row in fold.test) >= fold.origin


def test_redundant_default_features_are_not_used_by_xgb() -> None:
    from cafecaster.forecasting import XGBDemandModel

    names = XGBDemandModel(weather=True).features.feature_names()
    assert not set(DEFAULT_DROPPED_FEATURES) & set(names)
    assert "temperature_max" in names
    assert "precipitation_sum" in names
    assert "annual_cos_1" in names
    assert "weekday_median_4" in names
    assert "weekday_median_8" in names


def test_calendar_features_include_known_vacation_periods() -> None:
    assert easter_sunday(2026) == date(2026, 4, 5)
    rows = (DailyDemand(date(2026, 7, 6), 10_000),)
    builder = FeatureBuilder().fit(rows)
    values = dict(zip(builder.feature_names(), builder.transform(rows)[0], strict=True))
    assert values["is_summer_vacation"] == 1
    assert values["is_winter_vacation"] == 0


def test_weekday_trend_uses_only_the_target_weekday() -> None:
    start = date(2025, 1, 6)  # Monday
    rows = []
    for offset in range(70):
        current = start + timedelta(days=offset)
        monday_week = offset // 7
        revenue = 10_000
        if current.weekday() == 0:
            revenue = 10_000 if monday_week < 6 else 12_000
        rows.append(DailyDemand(current, revenue))
    train = tuple(rows)
    target = (DailyDemand(start + timedelta(days=70), 0),)
    builder = FeatureBuilder(history=True).fit(train)
    values = dict(zip(
        builder.feature_names(),
        builder.transform(target, (target[0].demand_date,))[0],
        strict=True,
    ))
    assert values["weekday_trend_ratio_4v4"] == 1.2
