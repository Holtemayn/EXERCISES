from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

from cafecaster.client import OnlinePOSClient


def test_export_sales_unwraps_lines() -> None:
    client = OnlinePOSClient("https://example.test/api", "123", "secret")
    payload = {"sales": [{"line": {"id": 1}}, {"line": {"id": 2}}]}
    with patch.object(client, "_request", return_value=payload) as request:
        rows = client.export_sales(
            datetime(2026, 7, 11, tzinfo=ZoneInfo("Europe/Copenhagen")),
            datetime(2026, 7, 12, tzinfo=ZoneInfo("Europe/Copenhagen")),
        )
    assert rows == [{"id": 1}, {"id": 2}]
    assert request.call_args.args[0:2] == ("POST", "/exportSales")


def test_get_products_unwraps_envelope() -> None:
    client = OnlinePOSClient("https://example.test/api", "123", "secret")
    with patch.object(client, "_request", return_value={"products": [{"ID": 1}]}):
        assert client.get_products() == [{"ID": 1}]
