from __future__ import annotations

import argparse
import json

from cafecaster.operations import run_daily_pipeline


def main() -> None:
    parser = argparse.ArgumentParser(description="Kør CafeCasters daglige pipeline")
    parser.add_argument("--no-sync", action="store_true")
    parser.add_argument("--no-build", action="store_true")
    parser.add_argument("--retrain", action="store_true")
    args = parser.parse_args()
    result = run_daily_pipeline(
        sync=not args.no_sync,
        build_dashboard=not args.no_build,
        force_retrain=args.retrain,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
