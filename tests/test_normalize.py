"""Unit tests for the normalization layer (no database required)."""
from __future__ import annotations

from datetime import date

import polars as pl

from cloudcost import normalize


def _aws_raw() -> pl.DataFrame:
    return pl.DataFrame({
        "bill/BillingPeriodStartDate": ["2024-01-01", "2024-01-01"],
        "lineItem/UsageStartDate": ["2024-01-04T00:00:00Z", "2024-01-04T00:00:00Z"],
        "lineItem/UsageAccountId": ["111", "111"],
        "lineItem/LineItemType": ["Usage", "RIFee"],
        "lineItem/ProductCode": ["AmazonEC2", "AmazonEC2"],
        "lineItem/UsageType": ["BoxUsage", "ReservedFee"],
        "lineItem/UsageAmount": ["10.5", "1"],
        "lineItem/UnblendedCost": ["3.25", "8760.0"],
        "lineItem/CurrencyCode": ["USD", "USD"],
        "pricing/term": ["OnDemand", "Reserved"],
        "reservation/ReservationARN": ["", "arn:aws:ec2:x"],
        "reservation/StartTime": ["", "2024-01-04T00:00:00Z"],
        "reservation/EndTime": ["", "2025-01-01T00:00:00Z"],
        "reservation/TermLengthMonths": ["", "12"],
        "resourceTags/user": ['{"team": "data"}', "{}"],
    })


def test_aws_parses_types_and_dates():
    out = normalize.normalize_aws(_aws_raw())
    assert out["usage_date"].to_list() == [date(2024, 1, 4), date(2024, 1, 4)]
    assert out["unblended_cost"].to_list() == [3.25, 8760.0]
    assert out.schema["usage_date"] == pl.Date


def test_aws_blanks_become_null():
    out = normalize.normalize_aws(_aws_raw())
    # First (Usage) row has no reservation -> nulls; second (RIFee) is populated.
    assert out["reservation_arn"].to_list() == [None, "arn:aws:ec2:x"]
    assert out["reservation_start_date"].to_list() == [None, date(2024, 1, 4)]


def _gcp_raw() -> pl.DataFrame:
    return pl.DataFrame({
        "billing_account_id": ["acct", "acct"],
        "project": [{"id": "acme-prod"}, {"id": "acme-prod"}],
        "service": [{"description": "Compute Engine"}, {"description": "BigQuery"}],
        "sku": [{"description": "N2 core"}, {"description": "Commitment v1"}],
        "usage_start_time": ["2024-01-06T03:00:00Z", "2024-01-06T03:00:00Z"],
        "cost": [12.0, 7300.0],
        "currency": ["USD", "USD"],
        "cost_type": ["regular", "commitment"],
        "commitment_term_months": [None, 12],
        "commitment_start_date": [None, "2024-01-06"],
        "labels": [[{"key": "team", "value": "data"}], []],
    })


def test_gcp_unnests_and_keeps_commitment_term():
    out = normalize.normalize_gcp(_gcp_raw())
    assert out["project_id"].to_list() == ["acme-prod", "acme-prod"]
    assert out["service_description"].to_list() == ["Compute Engine", "BigQuery"]
    assert out["usage_date"].to_list() == [date(2024, 1, 6), date(2024, 1, 6)]
    # GCP already ships its commitment term parsed.
    assert out["commitment_term_months"].to_list() == [None, 12]


def test_gcp_handles_missing_commitment_columns():
    raw = _gcp_raw().drop("commitment_term_months", "commitment_start_date")
    out = normalize.normalize_gcp(raw)
    assert out["commitment_term_months"].to_list() == [None, None]
