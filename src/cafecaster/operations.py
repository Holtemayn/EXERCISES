from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
from typing import Any, Iterator
import uuid
from zoneinfo import ZoneInfo

from .client import OnlinePOSClient
from .config import EnrichmentSettings, PlandaySettings, Settings
from .enrichment import (
    DanishCalendarClient,
    OpenMeteoClient,
    sync_calendar,
    sync_historical_weather,
    sync_weather_forecast,
)
from .model_registry import (
    load_current_model,
    model_needs_retraining,
    predict_dayparts_from_registry,
    predict_from_registry,
    train_model_registry,
)
from .planday import PlandayClient, sync_planday
from .production_forecast import build_forecast_payload, write_forecast
from .storage import Warehouse
from .sync import backfill_sales, sync_products, sync_sales


COPENHAGEN = ZoneInfo("Europe/Copenhagen")


def _running_on_railway() -> bool:
    return any(os.getenv(name) for name in (
        "RAILWAY_PROJECT_ID", "RAILWAY_ENVIRONMENT_ID", "RAILWAY_SERVICE_ID",
    ))


def _training_allowed(force_retrain: bool) -> bool:
    if _running_on_railway():
        return False
    if force_retrain:
        return True
    value = os.getenv("CAFECASTER_ALLOW_TRAINING", "false").strip().lower()
    return value in {"1", "true", "yes", "on"}


def runtime_paths(db_path: Path) -> tuple[Path, Path]:
    model_dir = Path(os.getenv(
        "CAFECASTER_MODEL_DIR", db_path.parent / "models"
    ))
    forecast_path = Path(os.getenv(
        "CAFECASTER_FORECAST_PATH", db_path.parent / "forecast" / "latest.json"
    ))
    return model_dir, forecast_path


@contextmanager
def exclusive_pipeline_lock(db_path: Path) -> Iterator[None]:
    lock_path = db_path.parent / ".pipeline.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("w", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Et andet CafeCaster-job kører allerede") from exc
        yield


def _planday_available() -> bool:
    return all(os.getenv(name) for name in (
        "PLANDAY_CLIENT_ID", "PLANDAY_REFRESH_TOKEN", "PLANDAY_DEPARTMENT_ID",
        "PLANDAY_EMPLOYEE_GROUP_ID", "PLANDAY_REVENUE_UNIT_ID",
    ))


def _record_started(connection: Any, run_id: str, started_at: datetime) -> None:
    connection.execute(
        "INSERT INTO pipeline_runs VALUES (?, 'daily', ?, NULL, 'running', NULL, '{}', NULL)",
        [run_id, started_at],
    )


def _record_finished(
    db_path: Path,
    run_id: str,
    *,
    status: str,
    model_version: str | None = None,
    details: dict[str, Any] | None = None,
    error: str | None = None,
) -> None:
    with Warehouse(db_path) as warehouse:
        warehouse.connection.execute("""
            UPDATE pipeline_runs
            SET completed_at = CURRENT_TIMESTAMP, status = ?, model_version = ?,
                details = ?, error = ?
            WHERE run_id = ?
        """, [status, model_version, json.dumps(details or {}), error, run_id])


def _store_forecasts(
    connection: Any, payload: dict[str, Any], dayparts: list[dict[str, Any]]
) -> None:
    created_at = datetime.fromisoformat(payload["generated_at"])
    model_id = payload["model_version"]
    stamp = created_at.strftime("%Y%m%dT%H%M%SZ")
    for key in ("xgb", "summer_xgb", "tft"):
        batch_id = f"{stamp}-{model_id}-{key}"
        values = [(
            batch_id, day["date"], day[key],
            ((day.get("prediction_intervals") or {}).get(key) or {}).get("lower"),
            ((day.get("prediction_intervals") or {}).get(key) or {}).get("upper"),
            f"{model_id}:{key}", created_at, day["horizon"],
            json.dumps((day.get("explanations") or {}).get(key)),
        ) for day in payload["days"] if day.get(key) is not None]
        if not values:
            continue
        connection.executemany(
            """INSERT OR REPLACE INTO demand_forecast_daily (
                forecast_batch_id, target_date, predicted_net_sales,
                prediction_lower, prediction_upper, model_version, created_at,
                forecast_horizon, explanation
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            values,
        )
    xgb_batch_id = f"{stamp}-{model_id}-xgb"
    daypart_values = [(
        xgb_batch_id, row["date"], row["daypart"], row["predicted_net_sales"],
        None, None, f"{model_id}:xgb-daypart", created_at,
    ) for row in dayparts]
    if daypart_values:
        connection.executemany(
            "INSERT OR REPLACE INTO demand_forecast_dayparts VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            daypart_values,
        )


def _forecast_generated_on(connection: Any, run_date: Any) -> bool:
    return bool(connection.execute("""
        SELECT EXISTS (
            SELECT 1
            FROM demand_forecast_daily
            WHERE model_version LIKE '%:xgb'
              AND CAST(
                  created_at AT TIME ZONE 'Europe/Copenhagen' AS DATE
              ) = ?
        )
    """, [run_date]).fetchone()[0])


def _build_dashboard(db_path: Path, forecast_path: Path) -> None:
    environment = {
        **os.environ,
        "CAFECASTER_DB_PATH": str(db_path),
        "CAFECASTER_FORECAST_PATH": str(forecast_path),
    }
    subprocess.run(
        ["npm", "--prefix", "dashboard", "run", "build"],
        check=True, env=environment,
    )


def build_dashboard_from_state() -> dict[str, str]:
    """Rebuild the web UI from persisted data without syncing or forecasting."""
    settings = EnrichmentSettings.from_env()
    db_path = settings.db_path.resolve()
    _, forecast_path = runtime_paths(db_path)
    if not db_path.is_file():
        raise FileNotFoundError(f"Database mangler: {db_path}")
    if not forecast_path.is_file():
        raise FileNotFoundError(f"Forecastcache mangler: {forecast_path}")
    staffing_target = float(os.getenv("STAFFING_REVENUE_PER_HOUR_TARGET", "800"))
    with Warehouse(db_path) as warehouse:
        warehouse.connection.execute("""
            UPDATE staffing_rules
            SET revenue_per_staff_hour_target = ?, updated_at = CURRENT_TIMESTAMP
            WHERE rule_set_id = 'default'
        """, [staffing_target])
    _build_dashboard(db_path, forecast_path)
    return {
        "database": str(db_path), "forecast": str(forecast_path),
        "staffing_target": str(staffing_target),
    }


def _planday_sync_window(
    warehouse: Warehouse, *, first_sale: date, current_date: date
) -> tuple[date, date, bool]:
    historical_backfill = warehouse.get_synced_through("planday") is None
    start = first_sale if historical_backfill else current_date - timedelta(days=28)
    return start, current_date + timedelta(days=28), historical_backfill


def sync_sources(
    warehouse: Warehouse, *, now: datetime
) -> dict[str, Any]:
    online = Settings.from_env()
    enrichment = EnrichmentSettings.from_env()
    online_client = OnlinePOSClient(online.base_url, online.firma_id, online.token)
    products = sync_products(online_client, warehouse)
    end = now
    has_sales = warehouse.connection.execute("SELECT COUNT(*) FROM sales").fetchone()[0] > 0
    if not has_sales:
        bootstrap_start = os.getenv("CAFECASTER_BACKFILL_START")
        if not bootstrap_start:
            raise ValueError(
                "Tom database: sæt CAFECASTER_BACKFILL_START, fx 2023-02-01"
            )
        start = datetime.fromisoformat(bootstrap_start).replace(tzinfo=COPENHAGEN)
        backfill = backfill_sales(
            online_client, warehouse, start, end,
            delay=0.1, batch_days=3,
        )
        if backfill.days_failed:
            raise RuntimeError(
                f"Første backfill fejlede for {backfill.days_failed} dage"
            )
        sales = backfill.rows_received
    else:
        start = warehouse.get_synced_through("sales") or (end - timedelta(days=2))
        if start.tzinfo is None:
            start = start.replace(tzinfo=COPENHAGEN)
        sales = sync_sales(online_client, warehouse, start, end)

    bounds = warehouse.connection.execute(
        "SELECT MIN(sale_date), MAX(sale_date) FROM analytics_sales"
    ).fetchone()
    first_sale = bounds[0] or now.date()
    last_sale = bounds[1] or now.date()
    calendar_client = DanishCalendarClient(enrichment.calendar_api_url)
    weather_client = OpenMeteoClient(
        enrichment.weather_archive_url, enrichment.weather_forecast_url,
        enrichment.latitude, enrichment.longitude, enrichment.timezone,
    )
    calendar = sync_calendar(
        calendar_client, warehouse, first_sale.year, now.year + 2
    )
    latest_observed = warehouse.connection.execute(
        "SELECT MAX(weather_date) FROM weather_observed_hourly"
    ).fetchone()[0]
    archive_end = min(last_sale, now.date() - timedelta(days=5))
    archive_start = (
        latest_observed + timedelta(days=1) if latest_observed else first_sale
    )
    observed_weather = 0
    if archive_start <= archive_end:
        observed_weather = sync_historical_weather(
            weather_client, warehouse, archive_start, archive_end
        )
    forecast_weather = sync_weather_forecast(weather_client, warehouse, 15)

    planday = None
    if _planday_available():
        settings = PlandaySettings.from_env()
        warehouse.connection.execute("""
            UPDATE staffing_rules
            SET revenue_per_staff_hour_target = ?, updated_at = CURRENT_TIMESTAMP
            WHERE rule_set_id = 'default'
        """, [settings.revenue_per_staff_hour_target])
        planday_start, planday_end, historical_backfill = _planday_sync_window(
            warehouse, first_sale=first_sale, current_date=now.date()
        )
        result = sync_planday(
            PlandayClient(
                settings.client_id, settings.refresh_token,
                api_base_url=settings.api_base_url, token_url=settings.token_url,
            ),
            warehouse, planday_start, planday_end, settings.department_id,
            settings.employee_group_id,
        )
        warehouse.set_synced_through(
            "planday",
            datetime(
                planday_end.year, planday_end.month, planday_end.day,
                tzinfo=timezone.utc,
            ),
        )
        planday = {
            "shifts": result.shifts,
            "costs": result.shift_costs,
            "from": planday_start.isoformat(),
            "through": planday_end.isoformat(),
            "historical_backfill": historical_backfill,
        }
    return {
        "products": products, "sales": sales, "calendar": calendar,
        "observed_weather": observed_weather,
        "forecast_weather": forecast_weather, "planday": planday,
    }


def run_daily_pipeline(
    *,
    now: datetime | None = None,
    sync: bool = True,
    build_dashboard: bool = True,
    force_retrain: bool = False,
) -> dict[str, Any]:
    now = now or datetime.now(COPENHAGEN)
    if now.tzinfo is None:
        now = now.replace(tzinfo=COPENHAGEN)
    run_date = now.astimezone(COPENHAGEN).date()
    settings = EnrichmentSettings.from_env()
    db_path = settings.db_path.resolve()
    model_dir, forecast_path = runtime_paths(db_path)
    run_id = uuid.uuid4().hex
    details: dict[str, Any] = {}
    with exclusive_pipeline_lock(db_path):
        try:
            with Warehouse(db_path) as warehouse:
                _record_started(warehouse.connection, run_id, now.astimezone(timezone.utc))
                if sync:
                    details["sync"] = sync_sources(warehouse, now=now)
                retraining_due = model_needs_retraining(
                    model_dir, as_of=run_date, force=force_retrain
                )
                training_allowed = _training_allowed(force_retrain)
                retrained = False
                forecast_already_generated = (
                    _forecast_generated_on(warehouse.connection, run_date)
                    and (not force_retrain or _running_on_railway())
                )
                if forecast_already_generated:
                    if not forecast_path.is_file():
                        raise RuntimeError(
                            "Dagens forecast er registreret, men forecastcachen mangler; "
                            "kræver manuel gendannelse"
                        )
                    payload = json.loads(forecast_path.read_text(encoding="utf-8"))
                    details["forecast_skipped"] = "already_generated_today"
                else:
                    metadata = load_current_model(model_dir)
                    if retraining_due and training_allowed:
                        metadata = train_model_registry(
                            warehouse.connection, model_dir
                        )
                        retrained = True
                    if metadata is None:
                        raise RuntimeError(
                            "Modelregistret mangler en aktiv model. Træn lokalt med "
                            "scripts/train_models.py og deploy modelbundlet; Railway "
                            "træner aldrig modeller."
                        )
                    (
                        future, xgb_values, summer_xgb_values, tft_values,
                        metadata, explanations,
                    ) = predict_from_registry(warehouse.connection, model_dir)
                    dayparts = predict_dayparts_from_registry(
                        warehouse.connection, model_dir, future, xgb_values, metadata
                    )
                    payload = build_forecast_payload(
                        warehouse.connection, future, xgb_values, tft_values,
                        model_metadata=metadata,
                        summer_xgb_values=summer_xgb_values,
                        explanations=explanations,
                    )
                    payload["dayparts"] = dayparts
                    write_forecast(forecast_path, payload)
                    _store_forecasts(warehouse.connection, payload, dayparts)
                details.update({
                    "retrained": retrained,
                    "retraining_due": retraining_due,
                    "training_allowed": training_allowed,
                    "forecast_from": payload["forecast_from"],
                    "forecast_through": payload["forecast_through"],
                    "forecast_path": str(forecast_path),
                })
            if build_dashboard:
                _build_dashboard(db_path, forecast_path)
                details["dashboard_built"] = True
            _record_finished(
                db_path, run_id, status="success",
                model_version=payload["model_version"], details=details,
            )
            return {"run_id": run_id, "model": payload["model_version"], **details}
        except Exception as exc:
            try:
                _record_finished(
                    db_path, run_id, status="failed", details=details,
                    error=f"{type(exc).__name__}: {exc}",
                )
            except Exception:
                pass
            raise
