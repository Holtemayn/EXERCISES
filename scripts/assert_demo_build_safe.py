from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys


TEXT_SUFFIXES = {".html", ".js", ".css", ".json", ".txt", ".svg", ".map"}
FORBIDDEN_PLAINTEXT = (
    "api.onlinepos.dk", "openapi.planday.com", "id.planday.com",
    "cafecaster-vol4-production.up.railway.app", "ONLINEPOS_TOKEN",
    "PLANDAY_REFRESH_TOKEN", "PLANDAY_CLIENT_ID", "DATABASE_URL",
    "cafe flindt", "café flindt", "flindt", "ørsted", "oersted",
    "cafecaster",
)
QUOTED = re.compile(r"(?P<quote>['\"])(?P<value>(?:\\.|(?!\1).)*)\1", re.DOTALL)
HTML_TEXT = re.compile(r">([^<>]+)<")
URL = re.compile(r"https?://[^\s'\"<>]+")
GENERIC_BUILD_STRINGS = {"event", "events"}


def normalize(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip()).casefold()


def digest(value: str) -> str:
    return hashlib.sha256(normalize(value).encode("utf-8")).hexdigest()


def json_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from json_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from json_strings(item)


def candidate_strings(path: Path, text: str):
    yield path.name
    yield path.as_posix()
    if path.suffix == ".json":
        try:
            yield from json_strings(json.loads(text))
        except json.JSONDecodeError:
            pass
    for match in QUOTED.finditer(text):
        yield match.group("value")
    for match in HTML_TEXT.finditer(text):
        yield match.group(1)
    yield from URL.findall(text)


def scan(build: Path, fingerprints: Path) -> list[str]:
    payload = json.loads(fingerprints.read_text(encoding="utf-8"))
    forbidden = {
        value for values in payload.get("categories", {}).values() for value in values
    }
    findings: list[str] = []
    html_pages = []
    for path in sorted(build.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(build)
        if path.suffix in {".duckdb", ".db", ".sqlite", ".ckpt", ".ubj", ".pt", ".env"}:
            findings.append(f"forbudt filtype: {relative}")
            continue
        if path.suffix not in TEXT_SUFFIXES:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        lowered = text.casefold()
        for term in FORBIDDEN_PLAINTEXT:
            if term.casefold() in lowered:
                findings.append(f"forbudt klartekst i {relative}: {term}")
        for candidate in candidate_strings(relative, text):
            normalized = normalize(candidate)
            if (
                len(normalized) >= 3
                and normalized not in GENERIC_BUILD_STRINGS
                and digest(candidate) in forbidden
            ):
                findings.append(f"produktionsfingerprint i {relative}")
                break
        if path.suffix == ".html":
            html_pages.append((relative, text))
    for relative, text in html_pages:
        if "Syntetiske demo-data" not in text or "DEMO" not in text:
            findings.append(f"demo-markering mangler i {relative}")
    if not html_pages:
        findings.append("ingen HTML-sider i demo-build")
    return findings


def main() -> None:
    parser = argparse.ArgumentParser(description="Kontrollér bygget GastroPilot AI-demo")
    parser.add_argument("build", type=Path)
    parser.add_argument("--fingerprints", type=Path, required=True)
    args = parser.parse_args()
    findings = scan(args.build, args.fingerprints)
    if findings:
        print("\n".join(findings), file=sys.stderr)
        raise SystemExit(1)
    print("Demo-build godkendt: ingen kendte produktionsidentifikatorer eller integrationer")


if __name__ == "__main__":
    main()
