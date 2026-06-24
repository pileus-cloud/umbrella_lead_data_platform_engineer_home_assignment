"""Unify: copy the per-cloud tables into the unified cross-cloud table.

NOTE (Task B): this rebuilds the ENTIRE unified table on every run — it
truncates and re-reads all of aws_billing + gcp_billing regardless of what
changed. That is fine at small scale but does not, well, scale. Making this
incremental + idempotent (and the table efficient to query) is the
optimization task.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import Engine, text

from cloudcost import mappings

# Columns in the unified table, in insertion order.
_UNIFIED_COLS = "usage_date, provider, account_id, service, charge_category, unblended_cost, currency"


def _aws_select() -> str:
    service = mappings.sql_case("product_code", mappings.AWS_SERVICE_CATEGORY, mappings.DEFAULT_SERVICE)
    charge = mappings.sql_case("line_item_type", mappings.AWS_CHARGE_CATEGORY, mappings.DEFAULT_CHARGE)
    return (
        f"SELECT usage_date, 'aws' AS provider, usage_account_id AS account_id, "
        f"{service} AS service, {charge} AS charge_category, unblended_cost, currency "
        f"FROM aws_billing"
    )


def _gcp_select() -> str:
    service = mappings.sql_case("service_description", mappings.GCP_SERVICE_CATEGORY, mappings.DEFAULT_SERVICE)
    charge = mappings.sql_case("cost_type", mappings.GCP_CHARGE_CATEGORY, mappings.DEFAULT_CHARGE)
    return (
        f"SELECT usage_date, 'gcp' AS provider, project_id AS account_id, "
        f"{service} AS service, {charge} AS charge_category, cost AS unblended_cost, currency "
        f"FROM gcp_billing"
    )


def rebuild_unified(engine: Engine, dates: list[date] | None = None) -> None:
    """Rebuild the unified table from scratch.

    `dates` is accepted (so the pipeline can pass the current batch) but is
    deliberately ignored here — the naive implementation always does a full
    rebuild.
    """
    sql = (
        f"INSERT INTO unified_billing ({_UNIFIED_COLS}) "
        f"{_aws_select()} UNION ALL {_gcp_select()}"
    )
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE unified_billing"))
        conn.execute(text(sql))
