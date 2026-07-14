from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
from pathlib import Path
import re
import unicodedata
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
from .storage import Warehouse
from .planday import PlandayClient, sync_planday
from .sync import backfill_sales, sync_products, sync_sales


TZ = ZoneInfo("Europe/Copenhagen")


def parse_date(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=TZ)


def parse_day(value: str) -> date:
    return date.fromisoformat(value)


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", normalized.lower()).strip("-")


def main() -> None:
    parser = argparse.ArgumentParser(prog="cafecaster")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("sync-products", help="Sync the OnlinePOS product catalog")
    sales = subparsers.add_parser("sync-sales", help="Sync OnlinePOS sales in daily chunks")
    sales.add_argument("--from", dest="start", type=parse_date)
    sales.add_argument("--to", dest="end", type=parse_date)
    sales.add_argument("--days", type=int, default=2, help="Days to sync when --from is omitted")
    backfill = subparsers.add_parser("backfill-sales", help="Resumable historical sales import")
    backfill.add_argument("--from", dest="start", type=parse_date, required=True)
    backfill.add_argument("--to", dest="end", type=parse_date, required=True)
    backfill.add_argument("--delay", type=float, default=0.25, help="Seconds between daily requests")
    backfill.add_argument("--batch-days", type=int, default=3, help="Days requested per API call")
    subparsers.add_parser(
        "data-audit",
        help="Print dashboard-readiness and data-quality checks",
    )
    calendar = subparsers.add_parser(
        "sync-calendar", help="Sync Danish holidays and observances"
    )
    calendar.add_argument("--from-year", type=int)
    calendar.add_argument("--to-year", type=int)
    history = subparsers.add_parser(
        "sync-weather-history", help="Sync Open-Meteo historical hourly weather"
    )
    history.add_argument("--from", dest="start", type=parse_day)
    history.add_argument("--to", dest="end", type=parse_day)
    forecast = subparsers.add_parser(
        "sync-weather-forecast", help="Store the latest Open-Meteo forecast run"
    )
    forecast.add_argument("--days", type=int, default=16)
    enrich = subparsers.add_parser(
        "sync-enrichment", help="Sync calendar, historical weather, and forecast weather"
    )
    enrich.add_argument("--forecast-days", type=int, default=16)
    subparsers.add_parser(
        "enrichment-audit", help="Print calendar and weather feature coverage"
    )
    event = subparsers.add_parser(
        "add-event", help="Register a local business event for separate modelling"
    )
    event.add_argument("--date", dest="event_date", type=parse_day, required=True)
    event.add_argument("--name", required=True)
    event.add_argument("--type", dest="event_type", default="business_event")
    event.add_argument("--notes")
    event.add_argument("--source-url")
    event.add_argument(
        "--include-in-baseline", action="store_true",
        help="Keep the event in baseline training instead of isolating it",
    )
    subparsers.add_parser(
        "training-audit", help="Print model-training exclusions and retained coverage"
    )
    backtest_parser = subparsers.add_parser(
        "forecast-backtest", help="Compare forecasting models on leakage-safe time folds"
    )
    backtest_parser.add_argument(
        "--models", default="seasonal_median,calendar_trend,hgb",
        help="Comma-separated model names, including xgb_weekday(_weather)",
    )
    backtest_parser.add_argument("--horizon-days", type=int, default=16)
    backtest_parser.add_argument("--step-days", type=int, default=28)
    backtest_parser.add_argument("--min-train-days", type=int, default=365)
    backtest_parser.add_argument("--max-folds", type=int, default=12)
    backtest_parser.add_argument("--annual-fourier-order", type=int, default=2)
    backtest_parser.add_argument("--hgb-learning-rate", type=float, default=0.05)
    backtest_parser.add_argument("--hgb-max-iter", type=int, default=250)
    backtest_parser.add_argument("--hgb-max-leaf-nodes", type=int, default=15)
    backtest_parser.add_argument("--hgb-min-samples-leaf", type=int, default=20)
    backtest_parser.add_argument("--hgb-l2", type=float, default=1.0)
    backtest_parser.add_argument(
        "--hgb-loss", choices=("squared_error", "absolute_error"),
        default="squared_error",
    )
    backtest_parser.add_argument("--output", type=Path)
    backtest_parser.add_argument(
        "--evaluation", choices=("rolling", "latest", "random"), default="rolling"
    )
    backtest_parser.add_argument("--holdout-days", type=int, default=84)
    backtest_parser.add_argument("--random-folds", type=int, default=8)
    backtest_parser.add_argument("--random-seed", type=int, default=42)
    planday = subparsers.add_parser(
        "sync-planday", help="Sync planned shifts and TimeAndCost data from Planday"
    )
    planday.add_argument("--from", dest="start", type=parse_day)
    planday.add_argument("--to", dest="end", type=parse_day)
    subparsers.add_parser(
        "planday-audit", help="Print Planday coverage and staffing productivity"
    )
    args = parser.parse_args()

    if args.command == "forecast-backtest":
        from .forecasting import (
            BacktestConfig, backtest, backtest_folds, build_models,
            latest_holdout_folds, load_daily_demand, random_origin_folds,
        )

        settings = EnrichmentSettings.from_env()
        config = BacktestConfig(
            horizon_days=max(1, args.horizon_days),
            step_days=max(1, args.step_days),
            min_train_days=max(30, args.min_train_days),
            max_folds=max(1, args.max_folds),
            annual_fourier_order=max(0, args.annual_fourier_order),
        )
        names = [name.strip() for name in args.models.split(",") if name.strip()]
        with Warehouse(settings.db_path) as warehouse:
            rows = load_daily_demand(warehouse.connection)
        models = build_models(
            names,
            config.annual_fourier_order,
            hgb_parameters={
                "learning_rate": max(0.001, args.hgb_learning_rate),
                "max_iter": max(1, args.hgb_max_iter),
                "max_leaf_nodes": max(2, args.hgb_max_leaf_nodes),
                "min_samples_leaf": max(1, args.hgb_min_samples_leaf),
                "l2_regularization": max(0, args.hgb_l2),
                "prediction_length": config.horizon_days,
                "loss": args.hgb_loss,
            },
            xgb_parameters={"prediction_length": config.horizon_days},
        )
        if args.evaluation == "latest":
            folds = latest_holdout_folds(
                rows,
                holdout_days=max(config.horizon_days, args.holdout_days),
                horizon_days=config.horizon_days,
            )
            result = backtest_folds(folds, models, config)
        elif args.evaluation == "random":
            folds = random_origin_folds(
                rows,
                count=max(1, args.random_folds),
                horizon_days=config.horizon_days,
                min_train_days=config.min_train_days,
                exclude_latest_days=max(config.horizon_days, args.holdout_days),
                seed=args.random_seed,
            )
            result = backtest_folds(folds, models, config)
        else:
            result = backtest(rows, models, config)
        print(f"Backtest: {len(rows):,} usable days; {len(result.folds) // len(names)} folds")
        print(f"Evaluation: {args.evaluation}")
        print("Model                         WAPE      MAE      Bias   Staff-hour MAE")
        for row in result.summary():
            print(
                f"{row['model']:<28} {row['wape']:>6.1%} "
                f"{row['mae']:>8,.0f} {row['bias']:>9.1%} "
                f"{row['staffing_hours_mae']:>14.1f}"
            )
        if args.output:
            result.write_json(args.output)
            print(f"Wrote experiment details to {args.output}")
        return

    if args.command == "planday-audit":
        settings = EnrichmentSettings.from_env()
        with Warehouse(settings.db_path) as warehouse:
            counts = warehouse.connection.execute("""
                SELECT
                    (SELECT COUNT(*) FROM planday_shifts),
                    (SELECT MIN(shift_date) FROM planday_shifts),
                    (SELECT MAX(shift_date) FROM planday_shifts),
                    (SELECT COUNT(*) FROM planday_shift_costs),
                    (SELECT COUNT(*) FROM staffing_sales_dayparts
                        WHERE actual_revenue IS NOT NULL AND planned_staff_hours > 0),
                    (SELECT COUNT(*) FROM staffing_sales_dayparts
                        WHERE actual_staffing_status = 'labor_share_high'),
                    (SELECT COUNT(*) FROM staffing_sales_dayparts
                        WHERE actual_staffing_status = 'labor_share_low')
            """).fetchone()
            print(f"Planday shifts: {counts[0]:,} ({counts[1]} through {counts[2]})")
            print(f"Shifts with TimeAndCost: {counts[3]:,}")
            print(f"Historical staffed dayparts: {counts[4]:,}")
            print(f"Labor share high: {counts[5]:,}; labor share low: {counts[6]:,}")
        return

    if args.command == "sync-planday":
        settings = PlandaySettings.from_env()
        with Warehouse(settings.db_path) as warehouse:
            bounds = warehouse.connection.execute(
                "SELECT MIN(sale_date), MAX(sale_date) FROM analytics_sales"
            ).fetchone()
            today = datetime.now(TZ).date()
            start = args.start or bounds[0] or today
            end = args.end or (today + timedelta(days=28))
            if end < start:
                raise ValueError("--to must be on or after --from")
            warehouse.connection.execute("""
                UPDATE staffing_rules
                SET revenue_per_staff_hour_target = ?, updated_at = CURRENT_TIMESTAMP
                WHERE rule_set_id = 'default'
            """, [settings.revenue_per_staff_hour_target])
            client = PlandayClient(
                settings.client_id,
                settings.refresh_token,
                api_base_url=settings.api_base_url,
                token_url=settings.token_url,
            )
            result = sync_planday(
                client, warehouse, start, end,
                settings.department_id, settings.employee_group_id,
            )
            print(f"Synced {result.shifts:,} Planday shifts for {start}–{end}")
            print(f"Matched TimeAndCost data for {result.shift_costs:,} shifts")
        return

    enrichment_commands = {
        "sync-calendar", "sync-weather-history", "sync-weather-forecast",
        "sync-enrichment", "enrichment-audit", "add-event", "training-audit",
    }
    if args.command in enrichment_commands:
        settings = EnrichmentSettings.from_env()
        with Warehouse(settings.db_path) as warehouse:
            bounds = warehouse.connection.execute(
                "SELECT MIN(sale_date), MAX(sale_date) FROM analytics_sales"
            ).fetchone()
            today = datetime.now(TZ).date()
            first_sale = bounds[0] or today
            last_sale = bounds[1] or today

            if args.command == "enrichment-audit":
                counts = warehouse.connection.execute("""
                    SELECT
                        (SELECT COUNT(*) FROM calendar_events),
                        (SELECT MIN(weather_date) FROM weather_observed_hourly),
                        (SELECT MAX(weather_date) FROM weather_observed_hourly),
                        (SELECT COUNT(*) FROM weather_observed_hourly),
                        (SELECT COUNT(*) FROM weather_forecast_hourly),
                        (SELECT COUNT(*) FROM features_training_sale_lines WHERE has_weather),
                        (SELECT COUNT(*) FROM features_training_sale_lines)
                """).fetchone()
                print(f"Calendar events: {counts[0]:,}")
                print(f"Observed weather: {counts[1]} through {counts[2]} ({counts[3]:,} hours)")
                print(f"Stored forecast hours across runs: {counts[4]:,}")
                print(f"Sale lines with opening-hours weather: {counts[5]:,} / {counts[6]:,}")
                return

            if args.command == "add-event":
                warehouse.upsert_business_event(
                    args.event_date,
                    slugify(args.name),
                    args.name,
                    args.event_type,
                    exclude_from_baseline=not args.include_in_baseline,
                    source_url=args.source_url,
                    notes=args.notes,
                )
                print(f"Registered {args.name} on {args.event_date}")
                return

            if args.command == "training-audit":
                rule = warehouse.connection.execute("""
                    SELECT opening_start_hour, opening_end_hour, max_check_net_sales,
                           min_daily_net_sales, reversal_window_minutes
                    FROM training_rules WHERE is_active
                    ORDER BY updated_at DESC LIMIT 1
                """).fetchone()
                line_counts = warehouse.connection.execute("""
                    SELECT
                        COUNT(*),
                        COUNT(*) FILTER (WHERE is_transaction_eligible),
                        COUNT(*) FILTER (WHERE NOT is_within_opening_hours),
                        COUNT(*) FILTER (WHERE is_large_check),
                        COUNT(*) FILTER (WHERE is_reversal_pair),
                        COUNT(*) FILTER (WHERE is_staff_product),
                        COUNT(*) FILTER (WHERE is_unmatched_negative)
                    FROM training_line_disposition
                """).fetchone()
                day_counts = warehouse.connection.execute("""
                    SELECT
                        COUNT(*),
                        COUNT(*) FILTER (WHERE is_baseline_eligible),
                        COUNT(*) FILTER (WHERE is_zero_day),
                        COUNT(*) FILTER (WHERE is_low_day),
                        COUNT(*) FILTER (WHERE is_event_day)
                    FROM training_day_quality
                """).fetchone()
                print(
                    f"Rules: hours {rule[0]:02d}:00–{rule[1]:02d}:00, "
                    f"check <= {rule[2]:,.0f} DKK, day >= {rule[3]:,.0f} DKK, "
                    f"reversal window {rule[4]} minutes"
                )
                print(f"Eligible sale lines: {line_counts[1]:,} / {line_counts[0]:,}")
                print(f"Outside-hours lines: {line_counts[2]:,}")
                print(f"Lines on checks over limit: {line_counts[3]:,}")
                print(f"Positive/negative reversal-pair lines: {line_counts[4]:,}")
                print(f"Staff-product lines: {line_counts[5]:,}")
                print(f"Unmatched negative lines: {line_counts[6]:,}")
                print(f"Baseline days: {day_counts[1]:,} / {day_counts[0]:,}")
                print(f"Zero days: {day_counts[2]:,}; low days: {day_counts[3]:,}; event days: {day_counts[4]:,}")
                return

            calendar_client = DanishCalendarClient(settings.calendar_api_url)
            weather_client = OpenMeteoClient(
                settings.weather_archive_url,
                settings.weather_forecast_url,
                settings.latitude,
                settings.longitude,
                settings.timezone,
            )
            if args.command in ("sync-calendar", "sync-enrichment"):
                start_year = getattr(args, "from_year", None) or first_sale.year
                end_year = getattr(args, "to_year", None) or (today.year + 2)
                count = sync_calendar(calendar_client, warehouse, start_year, end_year)
                print(f"Synced {count} Danish calendar events for {start_year}–{end_year}")
            if args.command in ("sync-weather-history", "sync-enrichment"):
                start = getattr(args, "start", None) or first_sale
                end = getattr(args, "end", None) or last_sale
                count = sync_historical_weather(weather_client, warehouse, start, end)
                print(f"Synced {count} observed opening-hours weather rows for {start}–{end}")
            if args.command in ("sync-weather-forecast", "sync-enrichment"):
                days = getattr(args, "days", None) or getattr(args, "forecast_days", 16)
                count = sync_weather_forecast(weather_client, warehouse, days)
                print(f"Stored {count} opening-hours rows from the latest {days}-day forecast")
            return

    settings = Settings.from_env()
    with Warehouse(settings.db_path) as warehouse:
        if args.command == "data-audit":
            audit = warehouse.connection.execute("""
                SELECT
                    COUNT(*) AS sale_lines,
                    COUNT(DISTINCT check_number) AS transactions,
                    MIN(sale_date) AS first_sale_date,
                    MAX(sale_date) AS last_sale_date,
                    ROUND(SUM(net_sales), 2) AS net_sales,
                    COUNT(*) FILTER (WHERE is_return) AS return_lines,
                    COUNT(*) FILTER (WHERE is_zero_value) AS zero_value_lines,
                    COUNT(*) FILTER (WHERE NOT in_current_catalog) AS historical_catalog_lines
                FROM analytics_sales
            """).fetchone()
            print(f"Sale lines: {audit[0]:,}")
            print(f"Transactions: {audit[1]:,}")
            print(f"Date range: {audit[2]} through {audit[3]}")
            print(f"Net sales: {audit[4]:,.2f} DKK")
            print(f"Return lines: {audit[5]:,}")
            print(f"Zero-value lines: {audit[6]:,}")
            print(f"Lines not in current product catalog: {audit[7]:,}")
            health = warehouse.connection.execute("""
                SELECT
                    COUNT(*) FILTER (WHERE NOT checkpoint_complete),
                    COUNT(*) FILTER (WHERE row_count_mismatch),
                    SUM(failed_attempts)
                FROM analytics_data_health_daily
            """).fetchone()
            print(f"Missing daily checkpoints: {health[0]:,}")
            print(f"Checkpoint row-count mismatches: {health[1]:,}")
            print(f"Recorded failed attempts: {health[2] or 0:,}")
            return

        client = OnlinePOSClient(settings.base_url, settings.firma_id, settings.token)
        if args.command == "sync-products":
            count = sync_products(client, warehouse)
            print(f"Synced {count} products")
            return

        if args.command == "backfill-sales":
            result = backfill_sales(
                client, warehouse, args.start, args.end,
                delay=max(0, args.delay), batch_days=max(1, args.batch_days),
            )
            print(
                f"Backfill finished: {result.days_completed} completed, "
                f"{result.days_skipped} skipped, {result.days_failed} failed, "
                f"{result.rows_received} lines received"
            )
            if result.days_failed:
                raise SystemExit(1)
            return

        end = args.end or datetime.now(TZ)
        start = args.start or warehouse.get_synced_through("sales") or (end - timedelta(days=args.days))
        if start.tzinfo is None:
            start = start.replace(tzinfo=TZ)
        count = sync_sales(client, warehouse, start, end)
        print(f"Synced {count} sales lines from {start.isoformat()} to {end.isoformat()}")


if __name__ == "__main__":
    main()
