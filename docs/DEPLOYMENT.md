# GitHub and Railway operations

CafeCaster runs as one persistent Railway service. The service serves the
Observable dashboard, updates data and runs inference every day. DuckDB and
forecasts live on the attached Railway volume. Trained model artifacts are
immutable files in the Docker image and are produced locally.

## Runtime flow

At startup, the service only rebuilds the dashboard from the persisted DuckDB
and latest forecast cache. Startup never calls OnlinePOS, enrichment sources or
the models.

Every day at 04:15 Europe/Copenhagen, one sequential pipeline:

1. syncs the OnlinePOS product catalogue and incremental sales;
2. syncs the Danish calendar, available observed weather and the latest 16-day
   Open-Meteo forecast;
3. syncs Planday from 28 days back through 28 days ahead when Planday variables
   are configured;
4. checks the bundled active model metadata and reports whether retraining is due;
5. never trains in Railway, even if a training flag is set accidentally;
6. loads the bundled Hovedforecast-XGB, Sommer-XGB, TFT checkpoint and TFT
   preprocessing parameters and runs inference;
7. runs the saved XGBoost daypart model, reconciles its four shares to the daily
   XGBoost forecast and calculates desired staffing;
8. stores all forecasts with their model ID and rebuilds the dashboard.

The forecast step has a Copenhagen-calendar-day guard. A restart, duplicate
trigger or retry can update sources and rebuild the dashboard, but cannot run a
second forecast for a day that already has a stored XGBoost batch.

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
   The first scheduled night performs the historical backfill and then runs
   inference with the model bundled in the image. Until then, `/healthz` reports
   `initializing` and the dashboard shows a temporary preparation page.
7. Enable automated volume backups in Railway after the first successful run.

Required persistence paths in production:

```text
CAFECASTER_DB_PATH=/app/data/cafecaster.duckdb
CAFECASTER_MODEL_DIR=/app/models
CAFECASTER_FORECAST_PATH=/app/data/forecast/latest.json
CAFECASTER_ALLOW_TRAINING=false
```

The Docker image defines these defaults. The attached `/app/data` volume holds
the mutable production state; `/app/models` comes from the deployed image.

## Monthly local model training

Train the complete Hovedforecast-XGB, Sommer-XGB, TFT and daypart bundle against
the local DuckDB:

```bash
uv run --extra production python scripts/train_models.py \
  --model-dir artifacts/models/production
```

Verify the new `metadata.json`, model ID and `trained_through`, then commit the
new directory and updated `current.json` to GitHub. Railway autodeploy builds a
new image containing the bundle. The next nightly inference loads that exact
version; Railway does not retrain it.

Keep `CAFECASTER_ALLOW_TRAINING=false` in Railway as an explicit declaration of
intent. Runtime guards additionally block training whenever Railway environment
identifiers are present. Normal retraining belongs in the local workflow above.

## GitHub flow

`.github/workflows/ci.yml` runs Python tests and an Observable build for pushes
and pull requests. A successful merge or push to `main` is then picked up by
Railway's GitHub autodeploy. CI does not receive production API secrets or the
production DuckDB. It only sees the committed, non-secret model bundle.

## Manual commands

Run inference with the current saved models:

```bash
python scripts/generate_forecast.py --force
```

Train a new local production bundle:

```bash
python scripts/train_models.py --model-dir artifacts/models/production
```

Run the full daily process immediately:

```bash
python scripts/daily_pipeline.py
```

`pipeline_runs` records start, completion, status, model version, details and
errors for operational monitoring.

## Failure semantics

Only a completely trained local model directory is activated. If local monthly
training fails, the previous `current.json` pointer remains unchanged and should
stay deployed. Railway fails clearly when the image has no active model; it does
not silently start training. The pipeline uses an exclusive file lock, so
overlapping manual and scheduled jobs fail safely. A failure in a later scheduled
run is logged and the last successfully built dashboard remains available.
