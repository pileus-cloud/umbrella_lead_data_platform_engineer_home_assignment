"""Load: write a normalized Polars frame into its per-cloud table.

Bulk-loaded with COPY (the fast path). The load is idempotent per usage_date:
the dates being loaded are deleted first, so re-running a day never duplicates.
"""
from __future__ import annotations

import json
from datetime import date

import polars as pl
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from cloudcost.db import raw_connection


def load_dataframe(table: sa.Table, df: pl.DataFrame, replace_dates: list[date]) -> int:
    """Replace `replace_dates` in `table` with the rows in `df` (idempotent).

    Returns the number of rows loaded.
    """
    cols = [c.name for c in table.columns if c.name != "id"]
    json_cols = {c.name for c in table.columns if isinstance(c.type, JSONB)}

    if not df.is_empty():
        df = df.select(cols)  # enforce column order matches the table

    with raw_connection() as conn, conn.cursor() as cur:
        if replace_dates:
            cur.execute(
                f"DELETE FROM {table.name} WHERE usage_date = ANY(%s)",
                (list(replace_dates),),
            )
        if df.is_empty():
            return 0
        with cur.copy(f"COPY {table.name} ({', '.join(cols)}) FROM STDIN") as copy:
            for row in df.iter_rows(named=True):
                copy.write_row([_encode(row[c], c in json_cols) for c in cols])
    return df.height


def _encode(value, is_json: bool):
    if value is None:
        return None
    if is_json:
        # dict/list -> JSON text; an already-JSON string passes through.
        return value if isinstance(value, str) else json.dumps(value)
    return value
