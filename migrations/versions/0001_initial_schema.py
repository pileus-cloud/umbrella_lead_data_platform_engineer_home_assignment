"""initial schema: per-cloud (aws, gcp) + unified billing tables

Revision ID: 0001
Revises:
Create Date: 2026-06-24
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

MONEY = sa.Numeric(18, 6)


def upgrade() -> None:
    op.create_table(
        "aws_billing",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("usage_date", sa.Date(), nullable=False),
        sa.Column("usage_account_id", sa.String(64), nullable=False),
        sa.Column("line_item_type", sa.String(32), nullable=False),
        sa.Column("product_code", sa.String(64), nullable=False),
        sa.Column("usage_type", sa.String(128)),
        sa.Column("pricing_term", sa.String(16)),
        sa.Column("usage_amount", sa.Numeric(20, 8)),
        sa.Column("unblended_cost", MONEY, nullable=False),
        sa.Column("currency", sa.String(8), nullable=False),
        sa.Column("reservation_arn", sa.String(256)),
        sa.Column("reservation_start_date", sa.Date()),
        sa.Column("reservation_end_date", sa.Date()),
        sa.Column("resource_tags", JSONB()),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_aws_billing_usage_date", "aws_billing", ["usage_date"])

    op.create_table(
        "gcp_billing",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("usage_date", sa.Date(), nullable=False),
        sa.Column("project_id", sa.String(64), nullable=False),
        sa.Column("service_description", sa.String(128), nullable=False),
        sa.Column("sku_description", sa.String(256)),
        sa.Column("cost", MONEY, nullable=False),
        sa.Column("currency", sa.String(8), nullable=False),
        sa.Column("cost_type", sa.String(32), nullable=False),
        sa.Column("commitment_term_months", sa.Integer()),
        sa.Column("commitment_start_date", sa.Date()),
        sa.Column("labels", JSONB()),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_gcp_billing_usage_date", "gcp_billing", ["usage_date"])

    op.create_table(
        "unified_billing",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("usage_date", sa.Date(), nullable=False),
        sa.Column("provider", sa.String(16), nullable=False),
        sa.Column("account_id", sa.String(64), nullable=False),
        sa.Column("service", sa.String(64), nullable=False),
        sa.Column("charge_category", sa.String(32), nullable=False),
        sa.Column("unblended_cost", MONEY, nullable=False),
        sa.Column("currency", sa.String(8), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("unified_billing")
    op.drop_index("ix_gcp_billing_usage_date", table_name="gcp_billing")
    op.drop_table("gcp_billing")
    op.drop_index("ix_aws_billing_usage_date", table_name="aws_billing")
    op.drop_table("aws_billing")
