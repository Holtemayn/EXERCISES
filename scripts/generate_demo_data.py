from __future__ import annotations

import argparse
import csv
from datetime import date, datetime, time, timedelta, timezone
import json
import math
import os
from pathlib import Path
import random
from zoneinfo import ZoneInfo

from cafecaster.storage import Warehouse


ROOT = Path(__file__).resolve().parents[1]
COPENHAGEN = ZoneInfo("Europe/Copenhagen")
DAYPART_SHARES = {
    "morning": 0.12,
    "lunch": 0.29,
    "afternoon": 0.43,
    "evening": 0.16,
}
PRODUCTS = (
    (101, "Nordlys Espresso", "Espresso & bryg", 34.0),
    (102, "Havnekant Americano", "Espresso & bryg", 38.0),
    (103, "Skovbryg Latte", "Espresso & bryg", 48.0),
    (104, "Eng Cappuccino", "Espresso & bryg", 45.0),
    (201, "Morgenbolle med ost", "Let morgen", 52.0),
    (202, "Yoghurt med bær", "Let morgen", 62.0),
    (301, "Ristet grøntsagssandwich", "Dagens køkken", 96.0),
    (302, "Kylling og urter", "Dagens køkken", 108.0),
    (303, "Sæsonsalat", "Dagens køkken", 102.0),
    (401, "Citronkage", "Sødt fra ovnen", 46.0),
    (402, "Kardemommesnurre", "Sødt fra ovnen", 42.0),
    (501, "Hyldeblomstbrus", "Kølige drikke", 44.0),
)
EMPLOYEE_IDS = (7101, 7102, 7103, 7104, 7105, 7106, 7107, 7108)
HOUR_WEIGHTS = {
    8: 0.015, 9: 0.045, 10: 0.065, 11: 0.10, 12: 0.13, 13: 0.12,
    14: 0.095, 15: 0.10, 16: 0.095, 17: 0.075, 18: 0.06, 19: 0.045,
    20: 0.03, 21: 0.025,
}


def _is_demo_mode() -> bool:
    return os.getenv("DEMO_MODE", "false").strip().lower() in {"1", "true", "yes", "on"}


def _guard_demo_environment() -> None:
    if not _is_demo_mode():
        raise RuntimeError("Demo-data må kun genereres med DEMO_MODE=true")
    forbidden = (
        "ONLINEPOS_FIRMA_ID", "ONLINEPOS_TOKEN", "PLANDAY_CLIENT_ID",
        "PLANDAY_REFRESH_TOKEN", "PLANDAY_DEPARTMENT_ID",
        "PLANDAY_EMPLOYEE_GROUP_ID", "PLANDAY_REVENUE_UNIT_ID", "DATABASE_URL",
    )
    present = [name for name in forbidden if os.getenv(name)]
    if present:
        raise RuntimeError(
            "Demo-build afviser produktions-/integrationsvariable: " + ", ".join(present)
        )


def daterange(start: date, end: date):
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def synthetic_events(start: date, end: date) -> dict[date, tuple[str, str]]:
    events: dict[date, tuple[str, str]] = {}
    for year in range(start.year, end.year + 1):
        candidates = (
            (date(year, 2, 14), "Vinterlys på torvet", "cultural_event"),
            (date(year, 5, 17), "Forårsmarked", "business_event"),
            (date(year, 8, 22), "Havnefest", "cultural_event"),
            (date(year, 11, 7), "Aftenkultur", "business_event"),
        )
        for event_date, name, kind in candidates:
            if start <= event_date <= end:
                events[event_date] = (name, kind)
    return events


def weather_for_day(value: date) -> tuple[float, float, float]:
    day = value.timetuple().tm_yday
    temperature = 9.5 + 10.5 * math.sin(2 * math.pi * (day - 105) / 365.25)
    rain = max(0.0, 2.8 * math.sin(day * 0.73) + 1.1 * math.cos(day * 0.19) - 0.9)
    sunshine = max(0.2, min(13.5, 6.2 + 4.8 * math.sin(2 * math.pi * (day - 82) / 365.25) - rain * 0.45))
    return temperature, rain, sunshine


def expected_revenue(value: date, events: dict[date, tuple[str, str]]) -> float:
    weekday_base = (13_800, 14_600, 15_500, 16_700, 22_800, 27_400, 18_900)
    day = value.timetuple().tm_yday
    seasonal = 1.0 + 0.18 * math.sin(2 * math.pi * (day - 95) / 365.25)
    shoulder = 1.0 + 0.045 * math.cos(4 * math.pi * (day - 35) / 365.25)
    trend = 1.045 ** (value.year - 2023)
    stable_noise = 1.0 + 0.035 * math.sin(value.toordinal() * 1.71)
    event_factor = 1.24 if value in events else 1.0
    return round(weekday_base[value.weekday()] * seasonal * shoulder * trend * stable_noise * event_factor, 2)


def choose_product(hour: int, index: int, rng: random.Random):
    if hour < 11:
        pool = PRODUCTS[0:6]
    elif hour < 15:
        pool = PRODUCTS[0:10]
    else:
        pool = PRODUCTS[0:4] + PRODUCTS[9:12]
    return pool[(index + rng.randrange(len(pool))) % len(pool)]


def build_sales(start: date, end: date, events: dict[date, tuple[str, str]]):
    rows = []
    line_id = 1_000_000
    check_id = 5_000_000
    for value in daterange(start, end):
        total = expected_revenue(value, events)
        rng = random.Random(value.toordinal() * 17)
        for hour, share in HOUR_WEIGHTS.items():
            transactions = 9 if value.weekday() < 4 else 12
            if hour in (11, 12, 13, 15, 16):
                transactions += 4
            hourly_total = total * share
            raw_weights = [0.78 + rng.random() * 0.48 for _ in range(transactions)]
            denominator = sum(raw_weights)
            for index, weight in enumerate(raw_weights):
                product_id, product, group, _ = choose_product(hour, index, rng)
                amount = 1 + ((value.day + hour + index) % 3 == 0)
                sold_local = datetime.combine(
                    value, time(hour, (index * 7 + value.day) % 60), COPENHAGEN
                )
                rows.append({
                    "id": line_id,
                    "chk": check_id,
                    "unix_timestamp": sold_local.astimezone(timezone.utc).timestamp(),
                    "product_id": product_id,
                    "product": product,
                    "product_group_id": product_id // 100,
                    "product_group": group,
                    "amount": str(amount).replace(".", ","),
                    "price": f"{hourly_total * weight / denominator:.2f}".replace(".", ","),
                    "discount": "0,00",
                    "payment_type": "Kort" if index % 5 else "Mobilbetaling",
                    "clerk": f"Demo-team {1 + (index + value.weekday()) % 6}",
                    "pax": amount,
                    "department": "Café Aurora · Havnepladsen",
                })
                line_id += 1
                check_id += 1
    return rows


def insert_sales_fast(connection, database: Path, sales: list[dict]) -> None:
    """Bulk-load deterministic rows; DuckDB executemany is too slow for image builds."""
    csv_path = database.parent / ".demo-sales-load.csv"
    fixed_sync = "2026-09-15T04:15:00+00:00"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow((
            "sale_line_id", "check_number", "sold_at", "product_id",
            "product_name", "product_group_id", "product_group", "amount",
            "price", "discount", "payment_type", "clerk", "pax", "department",
            "ean_1", "ean_2", "ean_3", "ean_4", "raw_json", "synced_at",
        ))
        for row in sales:
            writer.writerow((
                row["id"], row["chk"],
                datetime.fromtimestamp(row["unix_timestamp"], timezone.utc).isoformat(),
                row["product_id"], row["product"], row["product_group_id"],
                row["product_group"], str(row["amount"]).replace(",", "."),
                str(row["price"]).replace(",", "."),
                str(row["discount"]).replace(",", "."), row["payment_type"],
                row["clerk"], row["pax"], row["department"], "", "", "", "",
                json.dumps({"synthetic": True}, separators=(",", ":")), fixed_sync,
            ))
    escaped = str(csv_path).replace("'", "''")
    try:
        connection.execute(f"COPY sales FROM '{escaped}' (HEADER, NULL '')")
    finally:
        csv_path.unlink(missing_ok=True)


def build_weather(start: date, end: date, *, forecast: bool = False):
    rows = []
    for value in daterange(start, end):
        temperature, rain, sunshine = weather_for_day(value)
        for hour in range(8, 22):
            daylight = max(0.0, math.sin(math.pi * (hour - 7) / 15))
            hourly_rain = rain / 14 if 11 <= hour <= 18 else rain / 28
            rows.append({
                "weather_date": value,
                "weather_hour": hour,
                "temperature_2m": round(temperature + 3.5 * math.sin(math.pi * (hour - 9) / 13), 2),
                "apparent_temperature": round(temperature - 0.8, 2),
                "relative_humidity_2m": round(78 - daylight * 22 + hourly_rain * 2, 2),
                "precipitation": round(hourly_rain, 3),
                "rain": round(hourly_rain, 3),
                "showers": 0.0,
                "snowfall": 0.0,
                "precipitation_probability": round(min(95, 18 + rain * 11), 1) if forecast else None,
                "weather_code": 61 if hourly_rain > 0.15 else (2 if daylight < 0.55 else 1),
                "weather_type": "rain" if hourly_rain > 0.15 else "cloudy",
                "is_thunder": False,
                "cloud_cover": round(min(95, 42 + rain * 8), 1),
                "cloud_cover_low": round(min(90, 35 + rain * 7), 1),
                "cloud_cover_mid": 28.0,
                "cloud_cover_high": 18.0,
                "sunshine_duration": round(sunshine * 3600 / 14 if daylight > 0.25 else 0, 2),
                "shortwave_radiation": round(520 * daylight, 2),
                "wind_speed_10m": round(9 + 4 * math.sin(value.toordinal() * 0.31), 2),
                "wind_direction_10m": float((value.toordinal() * 23 + hour * 7) % 360),
                "wind_gusts_10m": 18.0,
                "source": "GastroPilot AI synthetic weather v1",
            })
    return rows


def build_shifts(start: date, end: date, events: dict[date, tuple[str, str]]):
    shifts = []
    costs = []
    shift_id = 8_000_000
    templates = ((8, 16), (10, 18), (12, 20), (15, 23), (9, 15), (17, 23))
    for value in daterange(start, end):
        revenue = expected_revenue(value, events)
        count = 4 + int(revenue >= 25_000) + int(revenue >= 31_000)
        for index, (start_hour, end_hour) in enumerate(templates[:count]):
            employee = EMPLOYEE_IDS[(value.toordinal() + index) % len(EMPLOYEE_IDS)]
            hours = end_hour - start_hour
            shifts.append({
                "id": shift_id,
                "departmentId": 9001,
                "employeeId": employee,
                "employeeGroupId": 9002,
                "positionId": 9100 + index % 3,
                "shiftTypeId": 9201,
                "punchClockShiftId": None,
                "status": "Approved",
                "date": value.isoformat(),
                "startDateTime": f"{value.isoformat()}T{start_hour:02d}:00:00",
                "endDateTime": f"{value.isoformat()}T{end_hour:02d}:00:00",
                "dateTimeModified": f"{value.isoformat()}T06:00:00+00:00",
            })
            costs.append({
                "shiftId": shift_id,
                "duration": f"0:{hours:02d}:00",
                "cost": round(hours * (182 + employee % 4 * 4), 2),
                "employeeId": employee,
                "date": value.isoformat(),
                "shiftTypeId": 9201,
                "positionId": 9100 + index % 3,
            })
            shift_id += 1
    return shifts, costs


def insert_forecasts(
    connection, as_of: date, events: dict[date, tuple[str, str]], forward_days: int = 400
):
    generated = datetime.combine(as_of, time(4, 15), timezone.utc)
    daily_rows = []
    daypart_rows = []
    for history_offset in range(90, 0, -1):
        target = as_of - timedelta(days=history_offset)
        actual = expected_revenue(target, events)
        for horizon in (1, 3, 10):
            predicted = actual * (1 + 0.035 * math.sin(target.toordinal() * 0.43 + horizon))
            created = datetime.combine(target - timedelta(days=horizon - 1), time(4, 15), timezone.utc)
            for model, multiplier in (("xgb", 1.0), ("summer_xgb", 1.012), ("tft", 0.988)):
                daily_rows.append((
                    f"demo-history-{target}-{horizon}-{model}", target,
                    round(predicted * multiplier, 2), round(predicted * 0.90, 2),
                    round(predicted * 1.10, 2), f"demo-v1:{model}", created,
                    horizon, json.dumps({"available": True, "method": "synthetic benchmark"}),
                ))
    future_days = []
    for horizon in range(1, forward_days + 1):
        target = as_of + timedelta(days=horizon)
        primary = expected_revenue(target, events) * (1 + 0.015 * math.sin(horizon * 1.3))
        temperature, rain, sunshine = weather_for_day(target)
        values = {"xgb": primary, "summer_xgb": primary * 1.018, "tft": primary * 0.982}
        for model, predicted in values.items():
            daily_rows.append((
                f"demo-current-{model}", target, round(predicted, 2),
                round(predicted * 0.89, 2), round(predicted * 1.11, 2),
                f"demo-v1:{model}", generated, horizon,
                json.dumps({"available": True, "method": "synthetic demo"}),
            ))
        for part, share in DAYPART_SHARES.items():
            daypart_rows.append((
                "demo-current-xgb", target, part, round(primary * share, 2),
                None, None, "demo-v1:xgb-daypart", generated,
            ))
        if horizon <= 16:
            future_days.append({
                "date": target.isoformat(),
                "horizon": horizon,
                "xgb": round(values["xgb"], 2),
                "summer_xgb": round(values["summer_xgb"], 2),
                "tft": round(values["tft"], 2),
                "temperature_max": round(temperature + 3.2, 1),
                "precipitation_sum": round(rain, 1),
                "sunshine_hours": round(sunshine, 1),
                "calendar_events": None,
                "business_events": events.get(target, (None,))[0],
                "prediction_intervals": {
                    model: {
                        "lower": round(value * 0.89, 2),
                        "upper": round(value * 1.11, 2),
                        "observations": 90,
                    }
                    for model, value in values.items()
                },
                "explanations": {
                    "xgb": {
                        "available": True,
                        "summary": "Ugedag, sæson og dagsprofil driver prognosen.",
                        "baseline": round(primary * 0.94, 2),
                        "contributions": [],
                    },
                    "summer_xgb": {
                        "available": True,
                        "summary": "Sæsonmønstret er indregnet i demo-prognosen.",
                        "baseline": round(primary * 0.96, 2),
                        "contributions": [],
                    },
                    "tft": {"available": False},
                },
            })
    connection.executemany(
        "INSERT OR REPLACE INTO demand_forecast_daily VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        daily_rows,
    )
    connection.executemany(
        "INSERT OR REPLACE INTO demand_forecast_dayparts VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        daypart_rows,
    )
    return generated, future_days


def write_forecast(path: Path, generated: datetime, as_of: date, future_days: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "signature": "gastropilot-ai-synthetic-demo-v1",
        "model_version": "demo-v1",
        "generated_at": generated.isoformat(),
        "weather_run_at": generated.isoformat(),
        "training_through": as_of.isoformat(),
        "forecast_from": future_days[0]["date"],
        "forecast_through": future_days[-1]["date"],
        "training_window_days": 990,
        "weather_source": "GastroPilot AI synthetic weather v1",
        "models": {
            "xgb": {"label": "Hovedforecast-XGB", "role": "Hovedforecast", "latest_holdout_mae": 780, "latest_holdout_wape": 0.041},
            "summer_xgb": {"label": "Sommer-XGB", "role": "Sommerspecialist", "latest_holdout_mae": 825, "latest_holdout_wape": 0.044},
            "tft": {"label": "TFT-alternativ", "role": "Alternativt forecast", "latest_holdout_mae": 910, "latest_holdout_wape": 0.049},
        },
        "days": future_days,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def generate(
    database: Path, forecast_path: Path, as_of: date, forward_days: int = 400
) -> dict[str, int | str]:
    _guard_demo_environment()
    if database.exists():
        database.unlink()
    start = date(2023, 1, 1)
    if forward_days < 366:
        raise ValueError("Demoens fremtidshorisont skal være mindst 366 dage")
    forecast_end = as_of + timedelta(days=forward_days)
    events = synthetic_events(start, forecast_end)
    with Warehouse(database) as warehouse:
        connection = warehouse.connection
        connection.execute("DELETE FROM business_events")
        products = [{
            "ID": product_id, "name": name, "groupid": product_id // 100,
            "groupname": group, "standard_price": str(price).replace(".", ","),
            "description": f"Syntetisk demo-produkt i gruppen {group}",
        } for product_id, name, group, price in PRODUCTS]
        warehouse.upsert_products(products)
        sales = build_sales(start, as_of, events)
        insert_sales_fast(connection, database, sales)
        sales_per_day: dict[date, int] = {}
        for row in sales:
            value = datetime.fromtimestamp(
                row["unix_timestamp"], timezone.utc
            ).astimezone(COPENHAGEN).date()
            sales_per_day[value] = sales_per_day.get(value, 0) + 1
        for value in daterange(start, as_of):
            warehouse.mark_day_complete("sales", value, sales_per_day.get(value, 0))
        warehouse.upsert_observed_weather(build_weather(start, as_of))
        forecast_weather_start = as_of + timedelta(days=1)
        warehouse.insert_weather_forecast(
            datetime.combine(as_of, time(4, 0), timezone.utc),
            build_weather(forecast_weather_start, as_of + timedelta(days=16), forecast=True),
        )
        for event_date, (name, kind) in events.items():
            warehouse.upsert_business_event(
                event_date, f"demo-{event_date.isoformat()}", name, kind,
                notes="Syntetisk demo-event",
            )
        shifts, costs = build_shifts(as_of - timedelta(days=365), as_of + timedelta(days=84), events)
        warehouse.replace_planday_range(
            as_of - timedelta(days=365), as_of + timedelta(days=84), 9001, 9002,
            shifts, costs,
        )
        generated, future_days = insert_forecasts(
            connection, as_of, events, forward_days=forward_days
        )
        warehouse.set_synced_through("sales", datetime.combine(as_of, time(23, 0), timezone.utc))
    write_forecast(forecast_path, generated, as_of, future_days)
    return {
        "database": str(database), "forecast": str(forecast_path),
        "sales_lines": len(sales), "products": len(PRODUCTS),
        "shifts": len(shifts), "as_of": as_of.isoformat(),
        "forward_through": forecast_end.isoformat(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generér deterministiske GastroPilot AI-demo-data")
    parser.add_argument("--database", type=Path, default=ROOT / "data" / "demo-cafecaster.duckdb")
    parser.add_argument("--forecast", type=Path, default=ROOT / "data" / "demo-forecast.json")
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.fromisoformat(os.getenv("DEMO_AS_OF_DATE", "2026-09-15")))
    parser.add_argument(
        "--forward-days", type=int,
        default=int(os.getenv("DEMO_FORWARD_DAYS", "400")),
    )
    args = parser.parse_args()
    print(json.dumps(
        generate(args.database, args.forecast, args.as_of, args.forward_days),
        ensure_ascii=False,
    ))


if __name__ == "__main__":
    main()
