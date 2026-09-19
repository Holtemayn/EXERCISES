from __future__ import annotations

from datetime import date, timedelta
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path

import pytest

from cafecaster.storage import Warehouse
from scripts.assert_demo_build_safe import digest, scan
from scripts.generate_demo_data import (
    PRODUCTS,
    _guard_demo_environment,
    expected_revenue,
    insert_forecasts,
    synthetic_events,
)


ROOT = Path(__file__).resolve().parents[1]
SPEC = spec_from_file_location("cafecaster_demo_service", ROOT / "scripts" / "demo_service.py")
demo_service = module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(demo_service)


def test_demo_generation_requires_explicit_mode(monkeypatch) -> None:
    monkeypatch.delenv("DEMO_MODE", raising=False)
    with pytest.raises(RuntimeError, match="DEMO_MODE=true"):
        _guard_demo_environment()


def test_demo_generation_rejects_production_credentials(monkeypatch) -> None:
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("ONLINEPOS_TOKEN", "must-not-be-used")
    with pytest.raises(RuntimeError, match="ONLINEPOS_TOKEN"):
        _guard_demo_environment()


def test_demo_runtime_is_static_and_rejects_integrations(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(demo_service, "DIST", tmp_path)
    (tmp_path / "index.html").write_text("demo", encoding="utf-8")
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("PLANDAY_REFRESH_TOKEN", "must-not-be-used")
    with pytest.raises(RuntimeError, match="PLANDAY_REFRESH_TOKEN"):
        demo_service.validate_demo_runtime()


def test_demo_container_uses_static_nginx_runtime() -> None:
    dockerfile = (ROOT / "Dockerfile.demo").read_text(encoding="utf-8")
    runtime = dockerfile.split("FROM nginx:alpine AS runtime", 1)[1]
    assert "demo-nginx.conf" in runtime
    assert "dashboard/dist" in runtime
    assert "cafecaster" not in runtime.casefold()
    assert "python" not in runtime.casefold()


def test_forecast_dayparts_reconcile_with_daily_forecast(tmp_path) -> None:
    as_of = date(2026, 9, 15)
    events = synthetic_events(date(2026, 1, 1), date(2027, 1, 1))
    with Warehouse(tmp_path / "demo.duckdb") as warehouse:
        _, days = insert_forecasts(warehouse.connection, as_of, events)
        mismatches = warehouse.connection.execute("""
            WITH daily AS (
                SELECT target_date, predicted_net_sales
                FROM demand_forecast_daily
                WHERE forecast_batch_id = 'demo-current-xgb'
            ), parts AS (
                SELECT target_date, SUM(predicted_net_sales) AS predicted_net_sales
                FROM demand_forecast_dayparts
                WHERE forecast_batch_id = 'demo-current-xgb'
                GROUP BY target_date
            )
            SELECT COUNT(*) FROM daily JOIN parts USING (target_date)
            WHERE ABS(daily.predicted_net_sales - parts.predicted_net_sales) > 0.05
        """).fetchone()[0]
    assert len(days) == 16
    assert mismatches == 0
    with Warehouse(tmp_path / "demo.duckdb") as warehouse:
        latest = warehouse.connection.execute(
            "SELECT MAX(target_date) FROM demand_forecast_daily"
        ).fetchone()[0]
    assert latest >= as_of + timedelta(days=399)


def test_demo_rejects_a_forward_horizon_shorter_than_one_year(monkeypatch, tmp_path) -> None:
    from scripts.generate_demo_data import generate

    for name in (
        "ONLINEPOS_FIRMA_ID", "ONLINEPOS_TOKEN", "PLANDAY_CLIENT_ID",
        "PLANDAY_REFRESH_TOKEN", "PLANDAY_DEPARTMENT_ID",
        "PLANDAY_EMPLOYEE_GROUP_ID", "PLANDAY_REVENUE_UNIT_ID", "DATABASE_URL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DEMO_MODE", "true")
    with pytest.raises(ValueError, match="mindst 366 dage"):
        generate(tmp_path / "short.duckdb", tmp_path / "forecast.json", date(2026, 9, 15), 365)


def test_synthetic_sales_pattern_has_growth_seasonality_and_week_profile() -> None:
    events = synthetic_events(date(2023, 1, 1), date(2026, 12, 31))
    winter_monday = expected_revenue(date(2025, 1, 13), events)
    summer_monday = expected_revenue(date(2025, 7, 14), events)
    summer_saturday = expected_revenue(date(2025, 7, 12), events)
    prior_year_saturday = expected_revenue(date(2024, 7, 13), events)
    assert summer_monday > winter_monday
    assert summer_saturday > summer_monday
    assert summer_saturday > prior_year_saturday
    assert len({name for _, name, _, _ in PRODUCTS}) == len(PRODUCTS)


def test_leak_scanner_detects_a_fingerprinted_identifier(tmp_path) -> None:
    build = tmp_path / "dist"
    build.mkdir()
    (build / "index.html").write_text(
        "<aside>DEMO Syntetiske demo-data</aside><span>Fortroligt Kundenavn</span>",
        encoding="utf-8",
    )
    fingerprints = tmp_path / "fingerprints.json"
    fingerprints.write_text(json.dumps({
        "categories": {"test": [digest("Fortroligt Kundenavn")]}
    }), encoding="utf-8")
    assert scan(build, fingerprints) == ["produktionsfingerprint i index.html"]


def test_demo_pages_use_only_the_fictional_brand_and_venue() -> None:
    pages = (
        "index.md", "forecast.md", "staffing.md", "schedule.md",
        "udfyld-vagtplan.md",
    )
    forbidden = ("flindt", "ørsted", "oersted", "cafecaster")
    for page in pages:
        text = (ROOT / "dashboard" / "src" / page).read_text(encoding="utf-8")
        lowered = text.casefold()
        assert "GastroPilot AI" in text
        assert "Café Aurora, København" in text
        assert "AI-BI til restauration" in text
        assert not any(term in lowered for term in forbidden)


@pytest.mark.parametrize("forbidden_name", [
    "Café Flindt", "Flindt", "Ørsted", "Oersted", "CafeCaster",
])
def test_leak_scanner_rejects_legacy_customer_and_product_names(
    tmp_path, forbidden_name
) -> None:
    build = tmp_path / "dist"
    build.mkdir()
    (build / "index.html").write_text(
        f"<aside>DEMO Syntetiske demo-data</aside><span>{forbidden_name}</span>",
        encoding="utf-8",
    )
    fingerprints = tmp_path / "fingerprints.json"
    fingerprints.write_text('{"categories": {}}', encoding="utf-8")
    findings = scan(build, fingerprints)
    assert findings
    assert all(item.startswith("forbudt klartekst i index.html:") for item in findings)
