from datetime import date, timedelta

import numpy as np

from cafecaster.daypart_forecast import (
    DAYPARTS,
    DaypartDemand,
    DaypartFeatureBuilder,
)


def test_daypart_features_use_only_history_before_origin() -> None:
    start = date(2026, 1, 5)
    rows = []
    for week in range(10):
        current = start + timedelta(days=week * 7)
        rows.extend(
            DaypartDemand(current, part, 0.1 + index * 0.1)
            for index, part in enumerate(DAYPARTS)
        )
    builder = DaypartFeatureBuilder(start).fit(rows)
    target = DaypartDemand(start + timedelta(days=70), "lunch", None)
    values = builder.row(target, target.demand_date)
    assert len(values) == 26
    assert np.isclose(values[-2], 0.2)
    assert np.isclose(values[-1], 0.2)


def test_daypart_shares_are_a_complete_partition() -> None:
    assert DAYPARTS == ("morning", "lunch", "afternoon", "evening")
