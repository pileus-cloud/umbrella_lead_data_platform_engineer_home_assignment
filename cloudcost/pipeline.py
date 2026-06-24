"""Orchestrate the end-to-end ETL: extract -> normalize -> load -> unify.

Usage:
    python -m cloudcost.pipeline                 # process all available dates
    python -m cloudcost.pipeline --date 2024-02-01 --date 2024-02-02
"""
from __future__ import annotations

import argparse
from datetime import date

from cloudcost import extract, load, normalize, unify
from cloudcost.db import get_engine
from cloudcost.schema import aws_billing, gcp_billing


def run(dates: list[date] | None = None) -> None:
    engine = get_engine()
    if dates is None:
        dates = extract.available_dates()
    if not dates:
        print("No raw data found. Run `make data` first.")
        return

    print(f"Processing {len(dates)} date(s): {dates[0]} .. {dates[-1]}")

    aws_rows = load.load_dataframe(aws_billing, normalize.normalize_aws(extract.read_aws(dates)), dates)
    print(f"  aws_billing: loaded {aws_rows} rows")

    gcp_rows = load.load_dataframe(gcp_billing, normalize.normalize_gcp(extract.read_gcp(dates)), dates)
    print(f"  gcp_billing: loaded {gcp_rows} rows")

    unify.rebuild_unified(engine, dates)
    print("  unified_billing: rebuilt")


def _parse_args(argv: list[str] | None = None) -> list[date] | None:
    parser = argparse.ArgumentParser(description="Run the cloud-cost ETL pipeline.")
    parser.add_argument(
        "--date",
        action="append",
        dest="dates",
        type=date.fromisoformat,
        help="Process only this date (YYYY-MM-DD). Repeatable. Default: all available.",
    )
    return parser.parse_args(argv).dates


if __name__ == "__main__":
    run(_parse_args())
