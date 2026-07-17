from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import json
import time
from typing import Any, Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .storage import Warehouse


HOURLY_VARIABLES = (
    "temperature_2m",
    "apparent_temperature",
    "relative_humidity_2m",
    "precipitation",
    "rain",
    "showers",
    "snowfall",
    "weather_code",
    "cloud_cover",
    "cloud_cover_low",
    "cloud_cover_mid",
    "cloud_cover_high",
    "sunshine_duration",
    "shortwave_radiation",
    "wind_speed_10m",
    "wind_direction_10m",
    "wind_gusts_10m",
)
FORECAST_VARIABLES = HOURLY_VARIABLES + ("precipitation_probability",)

COPENHAGEN_SCHOOL_HOLIDAYS: dict[int, tuple[tuple[str, date, date, str], ...]] = {
    2022: (
        (
            "Vinterferie",
            date(2022, 2, 14),
            date(2022, 2, 18),
            "https://www.tidtilleg.dk/koebenhavn-skoleferie-2022-og-2023/",
        ),
        (
            "Påskeferie",
            date(2022, 4, 11),
            date(2022, 4, 18),
            "https://www.tidtilleg.dk/koebenhavn-skoleferie-2022-og-2023/",
        ),
        (
            "Kristi Himmelfartsferie",
            date(2022, 5, 26),
            date(2022, 5, 27),
            "https://www.tidtilleg.dk/koebenhavn-skoleferie-2022-og-2023/",
        ),
        (
            "Sommerferie",
            date(2022, 6, 27),
            date(2022, 8, 5),
            "https://vi.aula.dk/sites/vi.aula.dk/files/2023-02/"
            "Vejledende%20ferieplan%20%20for%202022-2023%20og%202023-2024_0.pdf",
        ),
        (
            "Efterårsferie",
            date(2022, 10, 17),
            date(2022, 10, 21),
            "https://vi.aula.dk/sites/vi.aula.dk/files/2023-02/"
            "Vejledende%20ferieplan%20%20for%202022-2023%20og%202023-2024_0.pdf",
        ),
        (
            "Juleferie",
            date(2022, 12, 22),
            date(2022, 12, 31),
            "https://vi.aula.dk/sites/vi.aula.dk/files/2023-02/"
            "Vejledende%20ferieplan%20%20for%202022-2023%20og%202023-2024_0.pdf",
        ),
    ),
}


class EnrichmentAPIError(RuntimeError):
    pass


class JSONClient:
    def __init__(self, *, timeout: float = 45, retries: int = 2) -> None:
        self.timeout = timeout
        self.retries = retries

    def get(self, url: str, params: dict[str, Any] | None = None) -> Any:
        query = f"?{urlencode(params)}" if params else ""
        request = Request(
            f"{url}{query}",
            headers={"Accept": "application/json", "User-Agent": "CafeCaster/0.1"},
        )
        for attempt in range(self.retries + 1):
            try:
                with urlopen(request, timeout=self.timeout) as response:
                    return json.loads(response.read().decode("utf-8"))
            except HTTPError as exc:
                if exc.code < 500 or attempt == self.retries:
                    raise EnrichmentAPIError(f"API returned HTTP {exc.code}: {url}") from exc
            except (URLError, TimeoutError, json.JSONDecodeError) as exc:
                if attempt == self.retries:
                    raise EnrichmentAPIError(f"API request failed for {url}: {exc}") from exc
            time.sleep(0.5 * (2**attempt))
        raise AssertionError("unreachable")


class DanishCalendarClient:
    def __init__(self, base_url: str, *, http: JSONClient | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.http = http or JSONClient()

    def events(self, year: int) -> list[dict[str, Any]]:
        payload = self.http.get(f"{self.base_url}/{year}")
        if not isinstance(payload, list):
            raise EnrichmentAPIError("Calendar API returned an invalid payload")
        return [row for row in payload if isinstance(row, dict)]


class OpenMeteoClient:
    def __init__(
        self,
        archive_url: str,
        forecast_url: str,
        latitude: float,
        longitude: float,
        timezone_name: str,
        *,
        http: JSONClient | None = None,
    ) -> None:
        self.archive_url = archive_url
        self.forecast_url = forecast_url
        self.latitude = latitude
        self.longitude = longitude
        self.timezone = timezone_name
        self.http = http or JSONClient()

    def historical(self, start: date, end: date) -> dict[str, Any]:
        return self._hourly(
            self.archive_url,
            HOURLY_VARIABLES,
            {"start_date": start.isoformat(), "end_date": end.isoformat()},
        )

    def forecast(self, days: int = 16) -> dict[str, Any]:
        return self._hourly(
            self.forecast_url,
            FORECAST_VARIABLES,
            {"forecast_days": max(1, min(days, 16))},
        )

    def _hourly(
        self, url: str, variables: tuple[str, ...], extra: dict[str, Any]
    ) -> dict[str, Any]:
        payload = self.http.get(url, {
            "latitude": self.latitude,
            "longitude": self.longitude,
            "timezone": self.timezone,
            "hourly": ",".join(variables),
            **extra,
        })
        hourly = payload.get("hourly") if isinstance(payload, dict) else None
        if not isinstance(hourly, dict) or not isinstance(hourly.get("time"), list):
            raise EnrichmentAPIError("Open-Meteo returned an invalid hourly payload")
        return payload


def weather_type(code: int | None) -> str:
    if code is None:
        return "unknown"
    if code == 0:
        return "clear"
    if code in (1, 2, 3):
        return "cloudy"
    if code in (45, 48):
        return "fog"
    if code in (51, 53, 55, 56, 57):
        return "drizzle"
    if code in (61, 63, 65, 66, 67):
        return "rain"
    if code in (71, 73, 75, 77):
        return "snow"
    if code in (80, 81, 82, 85, 86):
        return "showers"
    if code in (95, 96, 99):
        return "thunderstorm"
    return "unknown"


def parse_hourly(payload: dict[str, Any], *, source: str) -> list[dict[str, Any]]:
    hourly = payload["hourly"]
    times = hourly["time"]
    rows = []
    for index, timestamp in enumerate(times):
        local = datetime.fromisoformat(timestamp)
        if not 8 <= local.hour < 22:
            continue
        value = lambda key: (hourly.get(key) or [None] * len(times))[index]
        code_value = value("weather_code")
        code = int(code_value) if code_value is not None else None
        rows.append({
            "weather_date": local.date(),
            "weather_hour": local.hour,
            "temperature_2m": value("temperature_2m"),
            "apparent_temperature": value("apparent_temperature"),
            "relative_humidity_2m": value("relative_humidity_2m"),
            "precipitation": value("precipitation"),
            "rain": value("rain"),
            "showers": value("showers"),
            "snowfall": value("snowfall"),
            "precipitation_probability": value("precipitation_probability"),
            "weather_code": code,
            "weather_type": weather_type(code),
            "is_thunder": code in (95, 96, 99),
            "cloud_cover": value("cloud_cover"),
            "cloud_cover_low": value("cloud_cover_low"),
            "cloud_cover_mid": value("cloud_cover_mid"),
            "cloud_cover_high": value("cloud_cover_high"),
            "sunshine_duration": value("sunshine_duration"),
            "shortwave_radiation": value("shortwave_radiation"),
            "wind_speed_10m": value("wind_speed_10m"),
            "wind_direction_10m": value("wind_direction_10m"),
            "wind_gusts_10m": value("wind_gusts_10m"),
            "source": source,
        })
    return rows


def sync_calendar(
    client: DanishCalendarClient,
    warehouse: Warehouse,
    start_year: int,
    end_year: int,
) -> int:
    rows: list[dict[str, Any]] = []
    for year in range(start_year, end_year + 1):
        for event in client.events(year):
            event_date = date.fromisoformat(event["date"])
            is_holiday = bool(event.get("isHoliday"))
            is_optional = bool(event.get("isOptional"))
            is_day_off = bool(event.get("isDayOff"))
            rows.append({
                "event_date": event_date,
                "slug": str(event.get("slug") or event["name"]),
                "name": str(event["name"]),
                "category": "public_holiday" if is_holiday else "observance",
                "is_public_holiday": is_holiday,
                "is_observance": is_optional or not is_holiday,
                "is_day_off": is_day_off,
                "is_school_holiday": False,
                "source_url": (event.get("urls") or {}).get("year"),
                "raw_json": event,
            })
        for name, start, end, source_url in COPENHAGEN_SCHOOL_HOLIDAYS.get(year, ()):
            current = start
            while current <= end:
                rows.append({
                    "event_date": current,
                    "slug": f"school-holiday-{name.lower().replace(' ', '-')}",
                    "name": name,
                    "category": "school_holiday",
                    "is_public_holiday": False,
                    "is_observance": False,
                    "is_day_off": False,
                    "is_school_holiday": True,
                    "source_url": source_url,
                    "raw_json": {
                        "name": name,
                        "period_start": start.isoformat(),
                        "period_end": end.isoformat(),
                        "municipality": "København",
                    },
                })
                current += timedelta(days=1)
    return warehouse.upsert_calendar_events(rows)


def _year_chunks(start: date, end: date) -> Iterable[tuple[date, date]]:
    cursor = start
    while cursor <= end:
        chunk_end = min(end, date(cursor.year, 12, 31))
        yield cursor, chunk_end
        cursor = chunk_end + timedelta(days=1)


def sync_historical_weather(
    client: OpenMeteoClient, warehouse: Warehouse, start: date, end: date
) -> int:
    total = 0
    for chunk_start, chunk_end in _year_chunks(start, end):
        payload = client.historical(chunk_start, chunk_end)
        total += warehouse.upsert_observed_weather(
            parse_hourly(payload, source="open-meteo-archive")
        )
    return total


def sync_weather_forecast(
    client: OpenMeteoClient, warehouse: Warehouse, days: int = 16
) -> int:
    fetched_at = datetime.now(timezone.utc)
    rows = parse_hourly(client.forecast(days), source="open-meteo-forecast")
    return warehouse.insert_weather_forecast(fetched_at, rows)


@dataclass(frozen=True)
class EnrichmentSyncResult:
    calendar_events: int
    observed_hours: int
    forecast_hours: int
