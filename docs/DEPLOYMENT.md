# GitHub and Railway operations

CafeCaster runs as one persistent Railway service. The service serves the
Observable dashboard and runs the data pipeline every day. This is intentional:
DuckDB, model checkpoints and forecasts live on one attached Railway volume and
must not be split across independent cron and web services.

## Runtime flow

At startup and every day at 04:15 Europe/Copenhagen, the service:

1. syncs the OnlinePOS product catalogue and incremental sales;
2. syncs the Danish calendar, available observed weather and the latest 16-day
   Open-Meteo forecast;
3. syncs Planday from 28 days back through 28 days ahead when Planday variables
   are configured;
4. checks the active model metadata;
5. retrains XGBoost and TFT only when there is no active model or the calendar
   month differs from the model's training month;
6. loads the persisted XGBoost model, TFT checkpoint and TFT preprocessing
   parameters and runs inference;
7. runs the saved XGBoost daypart model, reconciles its four shares to the daily
   XGBoost forecast and calculates desired staffing;
8. stores all forecasts with their model ID and rebuilds the dashboard.

The schedule is DST-aware because it is calculated in `Europe/Copenhagen`.
`PIPELINE_HOUR` and `PIPELINE_MINUTE` can change the local run time.

## Railway setup

1. Create a Railway project and connect the GitHub repository
   `Holtemayn/CafeCaster-vol.4` on the `main` branch. Keep GitHub autodeploys on.
2. Create one service from the repository. Railway uses the root `Dockerfile`
   and `railway.json`.
3. Attach a persistent volume at `/app/data`. Do not mount it during the image
   build; Railway mounts volumes when the service starts.
4. Generate a public domain for the service. `/healthz` is the deployment
   healthcheck.
5. Configure all variables from `.env.example` in Railway. Secrets belong in
   Railway variables, never in GitHub or the repository.
6. Set `CAFECASTER_BACKFILL_START=2023-02-01` for the first empty-volume run.
   The first deployment performs the historical backfill and initial model
   training. `/healthz` reports `initializing` while this runs and the dashboard
   shows a temporary preparation page.
7. Enable automated volume backups in Railway after the first successful run.

Required persistence paths in production:

```text
CAFECASTER_DB_PATH=/app/data/cafecaster.duckdb
CAFECASTER_MODEL_DIR=/app/data/models
CAFECASTER_FORECAST_PATH=/app/data/forecast/latest.json
```

The Docker image defines these defaults. The attached `/app/data` volume holds
the only mutable production state.

## GitHub flow

`.github/workflows/ci.yml` runs Python tests and an Observable build for pushes
and pull requests. A successful merge or push to `main` is then picked up by
Railway's GitHub autodeploy. CI does not receive production API secrets and does
not copy the production DuckDB or models into GitHub artifacts.

## Manual commands

Run inference with the current saved models:

```bash
python scripts/generate_forecast.py --force
```

Force a full retraining, inference and dashboard build:

```bash
python scripts/daily_pipeline.py --no-sync --retrain
```

Run the full daily process immediately:

```bash
python scripts/daily_pipeline.py
```

`pipeline_runs` records start, completion, status, model version, details and
errors for operational monitoring.

## Failure semantics

Only a completely trained model directory is activated. If monthly training
fails, the previous `current.json` pointer remains unchanged. The pipeline uses
an exclusive file lock, so overlapping manual and scheduled jobs fail safely.
Railway restarts the service when the startup pipeline fails. A failure in a
later scheduled run is logged and the last successfully built dashboard remains
available.
