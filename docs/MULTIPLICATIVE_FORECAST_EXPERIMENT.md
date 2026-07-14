# Multiplicative forecast experiment

## Hypothesis

Estimate sales as separate factors on the log scale:

`sales = level * weekday * annual season * calendar * weekday growth * weather`

The structural Ridge models estimate weekday/season/calendar and one annual growth
slope per weekday. The weather XGBoost is trained only on cross-fitted residuals
from the structural model. The outer evaluation remains walk-forward, so no future
sales enter a forecast fold.

Business-event days marked for baseline exclusion are omitted by the shared
`load_daily_demand` query. Weather in this experiment is observed weather and must
therefore be read as an oracle comparison, not a live forecast-weather score.

## Result

The primary evaluation is 14 single-day walk-forward targets in 2026. Targets are
selected every fourth day from a Monday, producing two balanced weekday cycles:
Monday, Friday, Tuesday, Saturday, Wednesday, Sunday and Thursday. The historical
16-day origins are retained only as a secondary robustness check.

| Evaluation | Current XGBoost MAE | Multiplicative MAE |
| --- | ---: | ---: |
| 14 selected 2026 days | 7,783 DKK | 12,175 DKK |
| First seven-day weekday cycle | 4,290 DKK | 9,822 DKK |
| Second seven-day weekday cycle | 11,276 DKK | 14,528 DKK |
| 8 historical time-correct origins | 6,543 DKK | 7,537 DKK |

The selected dates run from 2026-05-11 through 2026-07-02. Each target is a
separate walk-forward fold: all eligible observations before the target are used
for training, and only that target is scored. The sampling rule balances the score
across weekdays; it does not shuffle future observations into training.

The full-history structural fit estimates these annual growth rates:

| Weekday | Annual growth |
| --- | ---: |
| Monday | 18.9% |
| Tuesday | 22.0% |
| Wednesday | 24.3% |
| Thursday | 22.8% |
| Friday | 24.9% |
| Saturday | 17.1% |
| Sunday | 17.5% |

These are model effects, not causal estimates. With the current history, year,
weather and changing café operations remain partly confounded.

## Decision

Do not replace the production XGBoost with this standalone model. Keep the
component model as an interpretable challenger and use its weekday growth factors
as candidate engineered features in a future outer-CV experiment. More complete
years will make the separation of trend, season and weather more identifiable.

Run the study with:

```shell
uv run --extra dev python scripts/multiplicative_model_experiment.py
```

Detailed fold metrics and predictions are written to
`artifacts/forecasting/multiplicative-components-study.json`.
