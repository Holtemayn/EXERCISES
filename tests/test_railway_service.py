from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = spec_from_file_location(
    "cafecaster_railway_service", ROOT / "scripts" / "railway_service.py"
)
railway_service = module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(railway_service)


def test_startup_only_rebuilds_dashboard_and_schedules_nightly_run(
    monkeypatch,
) -> None:
    calls = []
    railway_service.READY.clear()
    railway_service.STOP.clear()
    monkeypatch.setattr(
        railway_service,
        "build_dashboard_from_state",
        lambda: calls.append("dashboard") or {"forecast": "latest.json"},
    )
    monkeypatch.setattr(
        railway_service,
        "run_daily_pipeline",
        lambda: calls.append("pipeline"),
    )
    monkeypatch.setattr(
        railway_service,
        "scheduler",
        lambda: calls.append("scheduler"),
    )

    railway_service.bootstrap_and_schedule()

    assert calls == ["dashboard", "scheduler"]
    assert railway_service.READY.is_set()
