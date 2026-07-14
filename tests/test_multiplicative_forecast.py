from datetime import date, timedelta
import math

import numpy as np

from cafecaster.forecasting import DailyDemand
from cafecaster.multiplicative_forecast import MultiplicativeWeatherModel


def synthetic_rows(days: int = 500) -> tuple[DailyDemand, ...]:
    start = date(2024, 1, 1)
    rows = []
    for offset in range(days):
        value_date = start + timedelta(days=offset)
        weekday = value_date.weekday()
        temperature = 4.0 + 16.0 * math.sin(2.0 * math.pi * offset / 365.25)
        rain = 8.0 if offset % 9 == 0 else 0.0
        log_sales = (
            math.log(20_000.0)
            + weekday * 0.035
            + offset / 365.25 * (0.05 + weekday * 0.005)
            + temperature * 0.012
            - rain * 0.018
        )
        rows.append(DailyDemand(
            demand_date=value_date,
            net_sales=math.exp(log_sales),
            temperature_max=temperature,
            precipitation_sum=rain,
            sunshine_hours=max(0.0, temperature / 2.0),
            wind_speed_mean=4.0,
        ))
    return tuple(rows)


def test_component_product_equals_prediction() -> None:
    rows = synthetic_rows()
    model = MultiplicativeWeatherModel(
        weather_estimators=30,
        weather_crossfit_folds=4,
        n_jobs=1,
    )
    model.fit(rows[:-14], rows[-14].demand_date)
    components = model.predict_components(rows[-14:])

    product = np.ones(14)
    for name in (
        "level",
        "weekday_factor",
        "season_factor",
        "calendar_factor",
        "year_trend_factor",
        "weather_factor",
        "calibration_factor",
    ):
        product *= components[name]

    assert np.allclose(product, model.predict(rows[-14:]))
    assert np.all(np.isfinite(product))
    assert np.all(product > 0)


def test_reports_one_growth_rate_per_weekday() -> None:
    rows = synthetic_rows()
    model = MultiplicativeWeatherModel(
        weather_estimators=10,
        weather_crossfit_folds=4,
        n_jobs=1,
    )
    model.fit(rows, rows[-1].demand_date + timedelta(days=1))

    growth = model.weekday_annual_growth()

    assert set(growth) == set(range(7))
    assert all(math.isfinite(value) for value in growth.values())
