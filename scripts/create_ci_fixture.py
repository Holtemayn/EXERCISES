from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sys

from cafecaster.storage import Warehouse


path = Path(sys.argv[1] if len(sys.argv) > 1 else "data/cafecaster.duckdb")
with Warehouse(path) as warehouse:
    warehouse.upsert_sales([{
        "id": 1,
        "chk": 1,
        "unix_timestamp": datetime(2026, 1, 1, 11, tzinfo=timezone.utc).timestamp(),
        "product_id": 1,
        "product": "Kaffe",
        "product_group_id": 1,
        "product_group": "Drikkevarer",
        "amount": "1,000",
        "price": "100,00",
        "discount": "0,00",
    }])
