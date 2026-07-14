from decimal import Decimal

from datetime import datetime, timezone

from cafecaster.storage import Warehouse, parse_decimal


def test_parse_danish_decimal() -> None:
    assert parse_decimal("1.234,56") == Decimal("1234.56")
    assert parse_decimal("45,00") == Decimal("45.00")
    assert parse_decimal(1) == Decimal("1")
    assert parse_decimal("") is None


def test_analytics_views_use_line_total_and_normalize_groups(tmp_path) -> None:
    with Warehouse(tmp_path / "test.duckdb") as warehouse:
        warehouse.upsert_sales([
            {
                "id": 1,
                "chk": 10,
                "unix_timestamp": datetime(2026, 7, 1, 10, tzinfo=timezone.utc).timestamp(),
                "product_id": 100,
                "product": " Coffee ",
                "product_group_id": 1,
                "product_group": "Hot   Drinks ",
                "amount": "2,000",
                "price": "80,00",
                "discount": "10,00",
            },
            {
                "id": 2,
                "chk": 11,
                "unix_timestamp": datetime(2026, 7, 1, 11, tzinfo=timezone.utc).timestamp(),
                "product_id": 100,
                "product": " Coffee ",
                "product_group_id": 1,
                "product_group": "Hot   Drinks ",
                "amount": "-1,000",
                "price": "-40,00",
                "discount": "0,00",
            },
        ])

        line = warehouse.connection.execute("""
            SELECT product_name, product_group, units, net_sales, gross_sales
            FROM analytics_sales WHERE sale_line_id = 1
        """).fetchone()
        assert line == ("Coffee", "Hot Drinks", 2, 80, 90)

        daily = warehouse.connection.execute("""
            SELECT net_sales, gross_sales, units, transactions, return_lines
            FROM analytics_daily
        """).fetchone()
        assert daily == (40, 50, 1, 2, 1)
