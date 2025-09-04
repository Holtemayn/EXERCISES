from __future__ import annotations

from importlib import metadata


def resolve_version() -> str:
    try:
        return metadata.version("ai4h")
    except Exception:
        try:
            import ai4h as _pkg  # type: ignore

            return getattr(_pkg, "__version__", "dev")
        except Exception:
            return "dev"


def main() -> None:
    print(f"ai4h {resolve_version()}")


if __name__ == "__main__":
    main()


