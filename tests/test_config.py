from pathlib import Path

from cafecaster.config import Settings


def test_settings_load_dotenv(tmp_path: Path, monkeypatch) -> None:
    for key in ("ONLINEPOS_BASE_URL", "ONLINEPOS_FIRMA_ID", "ONLINEPOS_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    env = tmp_path / ".env"
    env.write_text(
        "ONLINEPOS_BASE_URL=https://example.test/api\n"
        "ONLINEPOS_FIRMA_ID=123\n"
        "ONLINEPOS_TOKEN=secret\n",
        encoding="utf-8",
    )
    settings = Settings.from_env(env)
    assert settings.base_url == "https://example.test/api"
    assert settings.firma_id == "123"
