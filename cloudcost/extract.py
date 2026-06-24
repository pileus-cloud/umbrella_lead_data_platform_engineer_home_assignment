"""Extract: read raw provider exports off disk into Polars frames.

All columns are read as strings; type parsing is the normalize step's job
(keeps extraction dumb and parsing explicit/testable).
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import polars as pl

from cloudcost.config import RAW_DATA_DIR


def available_dates() -> list[date]:
    """Dates present in either provider's landing zone."""
    found: set[date] = set()
    for provider in ("aws", "gcp"):
        for p in (RAW_DATA_DIR / provider).glob("dt=*"):
            try:
                found.add(date.fromisoformat(p.name.removeprefix("dt=")))
            except ValueError:
                continue
    return sorted(found)


def _files(provider: str, filename: str, dates: list[date] | None) -> list[Path]:
    base = RAW_DATA_DIR / provider
    if dates is None:
        return sorted(base.glob(f"dt=*/{filename}"))
    out = []
    for d in dates:
        f = base / f"dt={d.isoformat()}" / filename
        if f.exists():
            out.append(f)
    return out


def read_aws(dates: list[date] | None = None) -> pl.DataFrame:
    files = _files("aws", "billing.csv", dates)
    if not files:
        return pl.DataFrame()
    frames = [pl.read_csv(f, infer_schema_length=0) for f in files]
    return pl.concat(frames, how="vertical_relaxed")


def read_gcp(dates: list[date] | None = None) -> pl.DataFrame:
    files = _files("gcp", "billing.ndjson", dates)
    if not files:
        return pl.DataFrame()
    frames = [pl.read_ndjson(f) for f in files]
    return pl.concat(frames, how="diagonal_relaxed")
