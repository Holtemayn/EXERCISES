from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os


def load_dotenv(path: Path = Path(".env")) -> None:
    """Load simple KEY=VALUE entries without overriding the process environment."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("\"").strip("'")
        os.environ.setdefault(key, value)


@dataclass(frozen=True)
class Settings:
    base_url: str
    firma_id: str
    token: str
    db_path: Path

    @classmethod
    def from_env(cls, dotenv_path: Path = Path(".env")) -> "Settings":
        load_dotenv(dotenv_path)
        values = {
            "ONLINEPOS_BASE_URL": os.getenv("ONLINEPOS_BASE_URL", ""),
            "ONLINEPOS_FIRMA_ID": os.getenv("ONLINEPOS_FIRMA_ID", ""),
            "ONLINEPOS_TOKEN": os.getenv("ONLINEPOS_TOKEN", ""),
        }
        missing = [name for name, value in values.items() if not value]
        if missing:
            raise ValueError(f"Missing required environment variables: {', '.join(missing)}")
        return cls(
            base_url=values["ONLINEPOS_BASE_URL"].rstrip("/"),
            firma_id=values["ONLINEPOS_FIRMA_ID"],
            token=values["ONLINEPOS_TOKEN"],
            db_path=Path(os.getenv("CAFECASTER_DB_PATH", "data/cafecaster.duckdb")),
        )


@dataclass(frozen=True)
class EnrichmentSettings:
    db_path: Path
    latitude: float
    longitude: float
    timezone: str
    weather_forecast_url: str
    weather_archive_url: str
    calendar_api_url: str

    @classmethod
    def from_env(cls, dotenv_path: Path = Path(".env")) -> "EnrichmentSettings":
        load_dotenv(dotenv_path)
        return cls(
            db_path=Path(os.getenv("CAFECASTER_DB_PATH", "data/cafecaster.duckdb")),
            latitude=float(os.getenv("WEATHER_LATITUDE", "55.6761")),
            longitude=float(os.getenv("WEATHER_LONGITUDE", "12.5683")),
            timezone=os.getenv("WEATHER_TIMEZONE", "Europe/Copenhagen"),
            weather_forecast_url=os.getenv(
                "WEATHER_API_BASE_URL", "https://api.open-meteo.com/v1/forecast"
            ).rstrip("/"),
            weather_archive_url=os.getenv(
                "WEATHER_ARCHIVE_API_BASE_URL",
                "https://archive-api.open-meteo.com/v1/archive",
            ).rstrip("/"),
            calendar_api_url=os.getenv(
                "CALENDAR_API_BASE_URL", "https://www.erderferie.dk/api/v1"
            ).rstrip("/"),
        )


@dataclass(frozen=True)
class PlandaySettings:
    db_path: Path
    client_id: str
    refresh_token: str
    redirect_uri: str
    department_id: int
    employee_group_id: int
    revenue_unit_id: int
    api_base_url: str
    token_url: str
    revenue_per_staff_hour_target: float

    @classmethod
    def from_env(cls, dotenv_path: Path = Path(".env")) -> "PlandaySettings":
        load_dotenv(dotenv_path)
        required = {
            "PLANDAY_CLIENT_ID": os.getenv("PLANDAY_CLIENT_ID", ""),
            "PLANDAY_REFRESH_TOKEN": os.getenv("PLANDAY_REFRESH_TOKEN", ""),
            "PLANDAY_DEPARTMENT_ID": os.getenv("PLANDAY_DEPARTMENT_ID", ""),
            "PLANDAY_EMPLOYEE_GROUP_ID": os.getenv("PLANDAY_EMPLOYEE_GROUP_ID", ""),
            "PLANDAY_REVENUE_UNIT_ID": os.getenv("PLANDAY_REVENUE_UNIT_ID", ""),
        }
        missing = [name for name, value in required.items() if not value]
        if missing:
            raise ValueError(f"Missing required environment variables: {', '.join(missing)}")
        return cls(
            db_path=Path(os.getenv("CAFECASTER_DB_PATH", "data/cafecaster.duckdb")),
            client_id=required["PLANDAY_CLIENT_ID"],
            refresh_token=required["PLANDAY_REFRESH_TOKEN"],
            redirect_uri=os.getenv("PLANDAY_REDIRECT_URI", ""),
            department_id=int(required["PLANDAY_DEPARTMENT_ID"]),
            employee_group_id=int(required["PLANDAY_EMPLOYEE_GROUP_ID"]),
            revenue_unit_id=int(required["PLANDAY_REVENUE_UNIT_ID"]),
            api_base_url=os.getenv("PLANDAY_API_BASE_URL", "https://openapi.planday.com").rstrip("/"),
            token_url=os.getenv("PLANDAY_TOKEN_URL", "https://id.planday.com/connect/token"),
            revenue_per_staff_hour_target=float(
                os.getenv("STAFFING_REVENUE_PER_HOUR_TARGET", "600")
            ),
        )
