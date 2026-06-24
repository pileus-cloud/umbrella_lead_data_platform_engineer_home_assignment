"""Normalize: turn each provider's raw frame into its per-cloud table shape.

This is where the two feeds' quirks are reconciled into typed columns:
parsing timestamps to dates, casting money, blanks -> NULL, unnesting structs.
"""
from __future__ import annotations

import polars as pl


def _blank_to_null(col: str) -> pl.Expr:
    return pl.when(pl.col(col).str.strip_chars() == "").then(None).otherwise(pl.col(col))


def _date_from_ts(col: str) -> pl.Expr:
    # Both feeds use an ISO timestamp; the calendar date is its first 10 chars.
    return pl.col(col).str.slice(0, 10).str.strptime(pl.Date, "%Y-%m-%d", strict=False)


def _ensure_columns(df: pl.DataFrame, cols: dict[str, pl.DataType]) -> pl.DataFrame:
    """Add any missing columns as typed nulls (a batch may lack e.g. commitments)."""
    missing = [pl.lit(None, dtype=dt).alias(name) for name, dt in cols.items() if name not in df.columns]
    return df.with_columns(missing) if missing else df


def normalize_aws(raw: pl.DataFrame) -> pl.DataFrame:
    if raw.is_empty():
        return raw
    # NOTE: reservation/TermLengthMonths exists in the feed but is deliberately
    # NOT carried through here (that is the warm-up task).
    return raw.select(
        usage_date=_date_from_ts("lineItem/UsageStartDate"),
        usage_account_id=pl.col("lineItem/UsageAccountId"),
        line_item_type=pl.col("lineItem/LineItemType"),
        product_code=pl.col("lineItem/ProductCode"),
        usage_type=pl.col("lineItem/UsageType"),
        pricing_term=pl.col("pricing/term"),
        usage_amount=pl.col("lineItem/UsageAmount").cast(pl.Float64, strict=False),
        unblended_cost=pl.col("lineItem/UnblendedCost").cast(pl.Float64, strict=False),
        currency=pl.col("lineItem/CurrencyCode"),
        reservation_arn=_blank_to_null("reservation/ReservationARN"),
        reservation_start_date=_date_from_ts("reservation/StartTime"),
        reservation_end_date=_date_from_ts("reservation/EndTime"),
        resource_tags=_blank_to_null("resourceTags/user"),
    )


def normalize_gcp(raw: pl.DataFrame) -> pl.DataFrame:
    if raw.is_empty():
        return raw
    raw = _ensure_columns(
        raw,
        {"commitment_term_months": pl.Int64, "commitment_start_date": pl.Utf8},
    )
    return raw.select(
        usage_date=_date_from_ts("usage_start_time"),
        project_id=pl.col("project").struct.field("id"),
        service_description=pl.col("service").struct.field("description"),
        sku_description=pl.col("sku").struct.field("description"),
        cost=pl.col("cost").cast(pl.Float64, strict=False),
        currency=pl.col("currency"),
        cost_type=pl.col("cost_type"),
        commitment_term_months=pl.col("commitment_term_months").cast(pl.Int64, strict=False),
        commitment_start_date=pl.col("commitment_start_date").str.strptime(pl.Date, "%Y-%m-%d", strict=False),
        labels=pl.col("labels"),
    )
