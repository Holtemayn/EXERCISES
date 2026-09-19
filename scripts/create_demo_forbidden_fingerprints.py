from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re

import duckdb


SENSITIVE_COLUMNS = {
    "products": ("name", "group_name", "ean_1", "ean_2", "description"),
    "sales": (
        "product_name", "product_group", "clerk", "department",
        "ean_1", "ean_2", "ean_3", "ean_4",
    ),
    "business_events": ("slug", "name", "source_url", "notes"),
}
SENSITIVE_ENV_NAMES = {
    "ONLINEPOS_FIRMA_ID", "ONLINEPOS_TOKEN", "PLANDAY_CLIENT_ID",
    "PLANDAY_REDIRECT_URI", "PLANDAY_REFRESH_TOKEN", "PLANDAY_DEPARTMENT_ID",
    "PLANDAY_EMPLOYEE_GROUP_ID", "PLANDAY_REVENUE_UNIT_ID",
}


def normalize(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip()).casefold()


def fingerprint(value: str) -> str | None:
    normalized = normalize(value)
    if len(normalized) < 3:
        return None
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def dotenv_values(path: Path) -> dict[str, str]:
    values = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.lstrip().startswith("#") or "=" not in raw:
            continue
        key, value = raw.split("=", 1)
        values[key.strip()] = value.strip().strip("\"'")
    return values


def collect(database: Path, dotenv: Path | None) -> dict[str, list[str]]:
    categories: dict[str, set[str]] = {}
    with duckdb.connect(str(database), read_only=True) as connection:
        for table, columns in SENSITIVE_COLUMNS.items():
            values: set[str] = set()
            for column in columns:
                for (value,) in connection.execute(
                    f'SELECT DISTINCT "{column}" FROM "{table}" WHERE "{column}" IS NOT NULL'
                ).fetchall():
                    digest = fingerprint(str(value))
                    if digest:
                        values.add(digest)
            categories[table] = values
    if dotenv:
        values = set()
        for key, value in dotenv_values(dotenv).items():
            if key in SENSITIVE_ENV_NAMES and value:
                digest = fingerprint(value)
                if digest:
                    values.add(digest)
        categories["environment"] = values
    return {key: sorted(values) for key, values in sorted(categories.items())}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Opret irreversible fingerprints til demoens lækagekontrol"
    )
    parser.add_argument("database", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--dotenv", type=Path)
    args = parser.parse_args()
    payload = {
        "algorithm": "sha256(normalized-casefolded-value)",
        "purpose": "Detect exact production identifiers without storing plaintext",
        "categories": collect(args.database, args.dotenv),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(sum(len(values) for values in payload["categories"].values()))


if __name__ == "__main__":
    main()
