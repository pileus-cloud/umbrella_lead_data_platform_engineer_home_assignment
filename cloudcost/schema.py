"""Warehouse schema — the single source of truth for table structure.

These SQLAlchemy Core tables are what Alembic's autogenerate diffs against, so
the workflow for a schema change is:

    1. edit the table definition here
    2. `alembic revision --autogenerate -m "..."`
    3. review the generated migration, then `make migrate`

Money is stored as NUMERIC(18, 6) (not float) so costs never drift.

Layout:
    aws_billing / gcp_billing  -- per-cloud, provider-native normalized columns
    unified_billing            -- common cross-cloud schema (the marts layer)
"""
from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

metadata = sa.MetaData()

# Reusable money type.
MONEY = sa.Numeric(18, 6)

# --------------------------------------------------------------------------- #
# Per-cloud: AWS (parsed from CUR-style CSV)
# --------------------------------------------------------------------------- #
aws_billing = sa.Table(
    "aws_billing",
    metadata,
    sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
    sa.Column("usage_date", sa.Date, nullable=False),
    sa.Column("usage_account_id", sa.String(64), nullable=False),
    sa.Column("line_item_type", sa.String(32), nullable=False),
    sa.Column("product_code", sa.String(64), nullable=False),
    sa.Column("usage_type", sa.String(128)),
    sa.Column("pricing_term", sa.String(16)),
    sa.Column("usage_amount", sa.Numeric(20, 8)),
    sa.Column("unblended_cost", MONEY, nullable=False),
    sa.Column("currency", sa.String(8), nullable=False),
    sa.Column("reservation_arn", sa.String(256)),
    sa.Column("reservation_start_date", sa.Date),
    sa.Column("reservation_end_date", sa.Date),
    # NOTE: reservation_term_months is intentionally NOT here yet (Task 0).
    sa.Column("resource_tags", JSONB),
    sa.Index("ix_aws_billing_usage_date", "usage_date"),
)

# --------------------------------------------------------------------------- #
# Per-cloud: GCP (parsed from billing-export-style NDJSON)
# --------------------------------------------------------------------------- #
gcp_billing = sa.Table(
    "gcp_billing",
    metadata,
    sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
    sa.Column("usage_date", sa.Date, nullable=False),
    sa.Column("project_id", sa.String(64), nullable=False),
    sa.Column("service_description", sa.String(128), nullable=False),
    sa.Column("sku_description", sa.String(256)),
    sa.Column("cost", MONEY, nullable=False),
    sa.Column("currency", sa.String(8), nullable=False),
    sa.Column("cost_type", sa.String(32), nullable=False),
    # GCP commitment (CUD) term ships parsed already — AWS is missing its
    # equivalent on purpose (that is the warm-up task).
    sa.Column("commitment_term_months", sa.Integer),
    sa.Column("commitment_start_date", sa.Date),
    sa.Column("labels", JSONB),
    sa.Index("ix_gcp_billing_usage_date", "usage_date"),
)

# --------------------------------------------------------------------------- #
# Unified: common cross-cloud schema
# --------------------------------------------------------------------------- #
unified_billing = sa.Table(
    "unified_billing",
    metadata,
    sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
    sa.Column("usage_date", sa.Date, nullable=False),
    sa.Column("provider", sa.String(16), nullable=False),
    sa.Column("account_id", sa.String(64), nullable=False),
    sa.Column("service", sa.String(64), nullable=False),
    sa.Column("charge_category", sa.String(32), nullable=False),
    sa.Column("unblended_cost", MONEY, nullable=False),
    # NOTE: amortized_cost is intentionally NOT here yet (Task A).
    sa.Column("currency", sa.String(8), nullable=False),
    # NOTE: unified_billing is a plain (non-partitioned) table today. Making the
    # rebuild incremental + efficient is Task B.
)

# Per-cloud tables keyed by provider — used by the loader.
PER_CLOUD_TABLES = {"aws": aws_billing, "gcp": gcp_billing}
