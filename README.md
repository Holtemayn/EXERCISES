# CafeCaster-vol.4

Den isolerede, syntetiske demo er dokumenteret i [docs/DEMO.md](docs/DEMO.md).

CaféCaster v4 is an OnlinePOS data platform for sales ingestion and product-demand forecasting.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
cp .env.example .env  # only if .env does not already exist
```

Fill in `ONLINEPOS_FIRMA_ID` and `ONLINEPOS_TOKEN` locally. Never commit `.env`.

## Sync data

```bash
cafecaster sync-products
cafecaster sync-sales --from 2026-07-11 --to 2026-07-12
cafecaster backfill-sales --from 2023-01-01 --to 2026-07-13
cafecaster sync-enrichment
```

Without dates, `sync-sales` resumes from its saved watermark. On the first run it imports the last two days. Sales are requested in daily chunks and deduplicated by OnlinePOS sale-line ID.

The local DuckDB database defaults to `data/cafecaster.duckdb`. Override it with `CAFECASTER_DB_PATH`.

`backfill-sales` requests three days at a time, splits the response by local sale date, and checkpoints every completed day. It continues past isolated failures and skips completed days when rerun. `--to` is exclusive, so use tomorrow's date to include today. Adjust pacing with `--delay` and window size with `--batch-days`.

## Analytics

Opening the warehouse creates four read-only semantic views: `analytics_sales`, `analytics_daily`, `analytics_product_daily`, and `analytics_data_health_daily`. Dashboard metrics should use these views rather than reimplementing revenue, return, or sync-health logic.

```bash
cafecaster data-audit
```

The prioritized product and dashboard roadmap is in [docs/PRODUCT_PLAN.md](docs/PRODUCT_PLAN.md).

### Calendar and weather enrichment

```bash
cafecaster sync-calendar
cafecaster sync-weather-history
cafecaster sync-weather-forecast --days 16
cafecaster sync-enrichment --forecast-days 16
cafecaster enrichment-audit
cafecaster training-audit
cafecaster add-event --date 2026-08-15 --name "Storskærm: Danmark–Sverige" --type football_screening
```

`sync-enrichment` is the command intended for a daily scheduler. It refreshes Danish public holidays, marked days and common days off; fills historical Open-Meteo weather across the sales range; and stores a new forecast run. Historical weather is kept hourly and joined to each sale line. Forecast features are exposed both per day and for `morning`, `lunch`, `afternoon`, and `evening`.

Only local Copenhagen hours 08:00–21:59 are stored. Hour 08 supplies pre-opening context to the morning forecast bracket. The sales brackets themselves remain 09:00–10:59, 11:00–13:29, 13:30–17:59, and 18:00–close.

The training and serving contracts are:

- `features_training_sale_lines`: historical calendar and weather on each sale line.
- `features_training_daily`: daily sales target with 08:00–21:59 weather features.
- `features_training_dayparts`: sales target and weather features for each daypart.
- `features_forecast_daily`: latest weather and calendar features for the daily model.
- `features_forecast_dayparts`: the same forecast run split into the four dayparts.
- `demand_forecast_reconciliation`: compares a daily sales prediction with the sum of four daypart predictions from the same batch and flags agreement within 10%.

Denmark has no single national school-holiday calendar: Copenhagen schools can set local plans. `is_school_holiday` is therefore kept as a dedicated, currently false feature until a specific school or municipal holiday source is selected. It is not inferred from national holidays.

Calendar data is provided by [ErDerFerie.dk](https://www.erderferie.dk/); weather data is provided by [Open-Meteo](https://open-meteo.com/).

### Clean model training data

Raw POS rows are immutable. The active `training_rules` row defines an auditable cleaning layer with these defaults:

- Keep local sale times from 08:00 through 21:59.
- Exclude every line on a check whose net total is over 5,000 DKK.
- Match equal and opposite product amounts within 30 minutes; remove both sides as a reversal pair.
- Exclude every product whose name contains `staff` (case-insensitive) as a personnel product.
- Exclude remaining unmatched negative lines.
- Exclude zero days and days with cleaned net sales below 5,000 DKK.
- Keep public holidays, marked days, local events and screenings out of baseline training.

`training_line_disposition` explains each rejected line. `training_day_quality` explains each rejected day. The model-ready baseline views are `features_training_daily_clean` and `features_training_dayparts_clean`; isolated events are available through `features_training_event_days` and the dashboard route `/events`.

Known EURO 2024 big-screen dates and recurring Sankt Hans dates are seeded in `business_events`. Register future venue-specific events with `cafecaster add-event`; these cannot be inferred reliably from a generic sports schedule because the venue may not screen every match.

Generic city events and festivals are deliberately not registered by default. They
need a documented, venue-relevant effect before becoming model inputs; otherwise
they remain analysis hypotheses rather than forecast features.

### Observable dashboard

```bash
cd dashboard
npm install
npm run dev
```

The daily report supports year and month selection; choosing a daily revenue bar updates the product-category and hourly-sales charts below it. The monthly report at `/months` compares months within a selected year. The weekly report at `/weeks` compares a selected weekday across the ISO weeks of a year and shows its characteristic products and sales hours.

Products whose names contain `staff` are retained in immutable raw POS data but excluded from both dashboard revenue and model-training calculations.

### Planday staffing

Configure the `PLANDAY_*` environment variables shown in `.env.example`, then sync assigned shifts and break-adjusted TimeAndCost data:

```bash
cafecaster sync-planday --from 2023-01-01 --to 2026-08-10
cafecaster planday-audit
```

The staffing report at `/staffing` compares cleaned revenue—or the latest future daypart forecast—with planned employee hours. It supports month selection, year-to-date ISO weeks, and weekday-by-ISO-week analysis. A separate daily-rhythm toggle breaks the selected day, week, or month into four dayparts, calculated as comparable revenue divided by comparable employee hours; unforecast future hours are excluded. The baseline is 800 DKK per employee hour. Full allocation and scope details are documented in `docs/PLANDAY.md`.

Every sales report with weather data includes one combined whole-day chart for opening hours 08:00–22:00: left gold bars show sunshine hours on a fixed 0–15 scale and right blue bars show rain on a fixed 0–40 mm scale. Temperature remains available in the weather summary.

The weekly sales report has separate `Uge` and `Ugedag` views: the first aggregates all sales days by ISO week, while the second follows a selected weekday through the year.

Sales report summaries include `Gns. købsværdi`, calculated as net revenue divided by units after the active filters.

## Test

```bash
pytest
```

## Forecast experiments

Install the optional forecasting dependencies and compare the first weather-free
models on expanding time folds:

```bash
python -m pip install -e '.[forecast]'
cafecaster forecast-backtest \
  --models seasonal_median,calendar_trend,hgb \
  --output artifacts/forecasting/first-daily-backtest.json
```

The initial experiment keeps calendar holidays and observances so their effects
can be learned, isolates venue-specific business events, and uses no weather.
Every test fold freezes history at its forecast origin so lag features cannot
read actual sales from inside the forecast horizon.

HGB hyperparameters can be varied directly, for example:

```bash
cafecaster forecast-backtest --annual-fourier-order 4 \
  --hgb-max-leaf-nodes 7 --hgb-min-samples-leaf 20 --hgb-l2 1
```

The JSON artifact records the complete backtest configuration, model
hyperparameters, fold metrics, and individual predictions.

Feature relevance can be re-audited with time-ordered out-of-sample permutation
importance and retraining ablations:

```bash
python scripts/feature_importance.py
python scripts/feature_group_ablation.py --study group
python scripts/feature_group_ablation.py --study single
python scripts/feature_group_ablation.py --study median
python scripts/feature_group_ablation.py --study median --evaluation latest
python scripts/feature_group_ablation.py --study weekday-trend
python scripts/feature_group_ablation.py --study weekday-trend --evaluation latest
```

Do not remove a column solely because its tree gain is small. Correlated and
sparse calendar features are checked as groups, and a removal is accepted only
when the retrained model preserves or improves out-of-sample error.

`weekday_trend_ratio_4v4` measures local growth for the target weekday only: the
median of its latest four known observations divided by the preceding four. It
is clipped to 0.75–1.25 and calculated strictly before the forecast origin.

### Article model benchmark

The models discussed in the Medium transformer overview can be screened with a
shared 16-day, leakage-safe experiment. Install the heavier optional dependencies:

```bash
python -m pip install -e '.[article-models]'
```

Run statistical models and the XGBoost reference separately from PyTorch on
macOS, then run each neural family in its own process:

```bash
python scripts/article_model_benchmark.py --folds 3 --neural-models none \
  --output artifacts/forecasting/article-statistical-benchmark.json
python scripts/article_model_benchmark.py --folds 3 --max-steps 100 \
  --neural-models autoformer,informer --only-neural \
  --output artifacts/forecasting/article-transformer-benchmark.json
python scripts/article_model_benchmark.py --folds 3 --max-steps 100 \
  --neural-models tft --only-neural \
  --output artifacts/forecasting/article-tft-benchmark.json
```

ARIMA uses `(2,1,2)`. SARIMAX uses `(1,1,1)×(1,0,1,7)` plus calendar and
weather covariates. Prophet uses Danish holidays, weekly/yearly seasonality and
the same known-future covariates. Autoformer and Informer use Hugging Face
Transformers; TFT uses PyTorch Forecasting. Neural models are deliberately small
CPU screening configurations, trained from scratch for 100 gradient steps.

Excluded event/quality days remain unobserved. A weekday median fills their
position only to create the regular training grid required by sequence models;
those imputed values are never scored. Historical observed weather remains an
oracle and must be replaced by archived as-of forecasts before production claims.

### Large XGBoost/TFT tuning

The reproducible large searches keep the newest 84 days out of parameter
selection and checkpoint every completed trial:

```bash
python scripts/tune_xgb_tft.py --model xgb --trials 40 --folds 10
python scripts/tune_xgb_tft.py --model tft --trials 12
```

The selected parameters, untouched holdout results and production recommendation
are documented in [docs/FORECAST_TUNING.md](docs/FORECAST_TUNING.md).

Two additional evaluation schemes are available. `latest` performs a rolling
simulation over the newest period. `random` samples historical forecast origins
with a fixed seed; unlike a shuffled row split, every fold still trains only on
data strictly before its origin.

```bash
cafecaster forecast-backtest --evaluation latest --holdout-days 84
cafecaster forecast-backtest --evaluation random --random-folds 8 --random-seed 42
```

`hgb_weather` is an explicitly optimistic diagnostic that uses observed weather
in historical folds. It estimates whether weather can explain forecast errors;
it must not be treated as production evidence until archived as-of weather
forecasts exist for the evaluated origins.

The default tree-model feature set removes constant or redundant columns:
`intercept`, the currently empty school-holiday flag, duplicate `is_day_off`,
mean temperature, and rainy-hour count. Their retained counterparts are the
fitted intercept, public-holiday flag, maximum temperature, and precipitation
sum. Both 4/8-week weekday means and medians are retained: median ablations
improved MAE on both random origins and the latest holdout only when the two
median windows were present together.

Known-ahead vacation flags cover Copenhagen-oriented winter (ISO week 7), Easter
(Palm Sunday through Easter Monday), summer (ISO weeks 27–32), autumn (ISO week
42), and Christmas (20 December through 5 January). These are model features,
not row exclusions. In the current five-origin diagnostic, keeping them reduced
the two-year XGBoost weather-oracle MAE from 5,758 to 5,615 DKK.

### Forecast dashboard

Generate the current 15-day XGBoost and TFT forecast from the latest stored
Open-Meteo run:

```bash
.venv/bin/python scripts/generate_forecast.py
```

The command uses the active model registry under `data/models` and writes the
result to `data/forecast/latest.json` by default. Model training is a separate
monthly operation; ordinary inference loads the XGBoost artifact, TFT checkpoint
and frozen TFT preprocessing parameters.

The shared XGBoost daypart model predicts the daily shares for morning, lunch,
afternoon and evening. Those shares are normalized to 100% and multiplied by
the daily XGBoost forecast. The reconciled values feed the staffing report,
which compares planned hours with desired hours at 800 DKK per staff hour and a
minimum average headcount for each daypart.

The Observable `/forecast` page shows XGBoost as the production candidate and
TFT as the parallel challenger; event dates are explicitly labelled as baseline
forecasts without an event uplift. Production scheduling and GitHub/Railway
setup are documented in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).
