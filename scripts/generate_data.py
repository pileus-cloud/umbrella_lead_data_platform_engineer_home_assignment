"""Generate deterministic synthetic raw billing data for two cloud providers.

Output (partitioned by ingest date, like a real export landing zone):

    data/raw/aws/dt=YYYY-MM-DD/billing.csv      -- CUR-style, wide, CSV
    data/raw/gcp/dt=YYYY-MM-DD/billing.ndjson   -- billing-export-style, nested, NDJSON

The two feeds deliberately have different shapes, column names, formats, and
quirks — normalizing them into one model is the point of the pipeline.

Run:  python -m scripts.generate_data
"""
from __future__ import annotations

import csv
import json
import random
import shutil
from datetime import date, timedelta

from cloudcost.config import RAW_DATA_DIR

SEED = 42
START_DATE = date(2024, 1, 1)
NUM_DAYS = 90

# --------------------------------------------------------------------------- #
# Static dimensions
# --------------------------------------------------------------------------- #
AWS_ACCOUNTS = ["100000000001", "100000000002", "200000000003", "200000000004"]
AWS_SERVICES = {
    "AmazonEC2": ["BoxUsage:m5.large", "BoxUsage:c5.xlarge"],
    "AmazonS3": ["TimedStorage-ByteHrs", "Requests-Tier1"],
    "AmazonRDS": ["InstanceUsage:db.r5.large"],
    "AWSLambda": ["Lambda-GB-Second"],
    "AmazonVPC": ["NatGateway-Hours"],
}
GCP_PROJECTS = ["acme-prod", "acme-staging", "acme-data", "acme-sandbox"]
GCP_SERVICES = {
    "Compute Engine": ["N2 Instance Core running", "N2 Instance Ram running"],
    "Cloud Storage": ["Standard Storage US", "Class A Operations"],
    "Cloud SQL": ["DB N1 standard core"],
    "BigQuery": ["Analysis (on-demand)"],
    "Networking": ["Network Egress GCP"],
}
TEAMS = ["data", "platform", "ml", "web"]
ENVS = ["prod", "dev", "staging"]

# Reserved Instance / Savings Plan purchases (AWS). Each is a single upfront
# "RIFee" line on its purchase date, prepaying the whole term.
AWS_RESERVATIONS = [
    # (offset_day, account, product_code, term_months, upfront_cost)
    (3, "100000000001", "AmazonEC2", 12, 8760.00),
    (10, "100000000001", "AmazonRDS", 36, 21600.00),
    (25, "200000000003", "AmazonEC2", 12, 4380.00),
    (45, "100000000002", "AmazonEC2", 36, 13140.00),
    (70, "200000000004", "AmazonRDS", 12, 6570.00),
]
# Committed Use Discounts (GCP). Single upfront "commitment" line per purchase.
GCP_COMMITMENTS = [
    # (offset_day, project, service, term_months, upfront_cost)
    (5, "acme-prod", "Compute Engine", 12, 7300.00),
    (20, "acme-data", "BigQuery", 36, 18250.00),
    (55, "acme-prod", "Cloud SQL", 12, 3650.00),
]


def _reset_output() -> None:
    for provider in ("aws", "gcp"):
        path = RAW_DATA_DIR / provider
        if path.exists():
            shutil.rmtree(path)


def _tags(rng: random.Random) -> dict:
    """A tag set that is sometimes incomplete (real tagging is messy)."""
    tags = {}
    if rng.random() > 0.15:
        tags["team"] = rng.choice(TEAMS)
    if rng.random() > 0.25:
        tags["env"] = rng.choice(ENVS)
    return tags


# --------------------------------------------------------------------------- #
# AWS (CUR-style CSV)
# --------------------------------------------------------------------------- #
AWS_HEADERS = [
    "bill/BillingPeriodStartDate",
    "lineItem/UsageStartDate",
    "lineItem/UsageAccountId",
    "lineItem/LineItemType",
    "lineItem/ProductCode",
    "lineItem/UsageType",
    "lineItem/UsageAmount",
    "lineItem/UnblendedCost",
    "lineItem/CurrencyCode",
    "pricing/term",
    "reservation/ReservationARN",
    "reservation/StartTime",
    "reservation/EndTime",
    "reservation/TermLengthMonths",  # <-- present in the feed; pipeline drops it (Task 0)
    "resourceTags/user",
]


def _all_days() -> list[date]:
    return [START_DATE + timedelta(days=i) for i in range(NUM_DAYS)]


def _in_window(d: date) -> bool:
    return START_DATE <= d < START_DATE + timedelta(days=NUM_DAYS)


def _build_aws(rng: random.Random) -> dict[date, list[dict]]:
    """Build AWS line items keyed by their own usage_date.

    Every row lands in the file for the day it is *used*, so the dt= partition
    always matches usage_date (which is what makes the per-date load idempotent).
    """
    by_date: dict[date, list[dict]] = {d: [] for d in _all_days()}

    # Regular on-demand usage lines.
    for day in _all_days():
        ts = f"{day.isoformat()}T00:00:00Z"
        bill_period = day.replace(day=1).isoformat()
        for account in AWS_ACCOUNTS:
            for product, usage_types in AWS_SERVICES.items():
                if rng.random() > 0.8:  # not every service every day
                    continue
                amount = round(rng.uniform(1, 500), 4)
                cost = round(amount * rng.uniform(0.01, 0.6), 6)
                by_date[day].append({
                    "bill/BillingPeriodStartDate": bill_period,
                    "lineItem/UsageStartDate": ts,
                    "lineItem/UsageAccountId": account,
                    "lineItem/LineItemType": "Usage",
                    "lineItem/ProductCode": product,
                    "lineItem/UsageType": rng.choice(usage_types),
                    "lineItem/UsageAmount": amount,
                    "lineItem/UnblendedCost": cost,
                    "lineItem/CurrencyCode": "USD",
                    "pricing/term": "OnDemand",
                    "reservation/ReservationARN": "",
                    "reservation/StartTime": "",
                    "reservation/EndTime": "",
                    "reservation/TermLengthMonths": "",
                    "resourceTags/user": json.dumps(_tags(rng)),
                })

    # Reserved-instance purchases: one upfront RIFee line on the purchase day,
    # plus discounted-usage lines on the following days.
    for offset, account, product, term, upfront in AWS_RESERVATIONS:
        purchase_day = START_DATE + timedelta(days=offset)
        end = date(purchase_day.year + term // 12, purchase_day.month, 1)
        arn = f"arn:aws:ec2:us-east-1:{account}:reserved-instances/{product.lower()}-{offset}"
        start_ts = f"{purchase_day.isoformat()}T00:00:00Z"
        end_ts = f"{end.isoformat()}T00:00:00Z"
        by_date[purchase_day].append({
            "bill/BillingPeriodStartDate": purchase_day.replace(day=1).isoformat(),
            "lineItem/UsageStartDate": start_ts,
            "lineItem/UsageAccountId": account,
            "lineItem/LineItemType": "RIFee",
            "lineItem/ProductCode": product,
            "lineItem/UsageType": f"{product}:ReservedFee",
            "lineItem/UsageAmount": 1,
            "lineItem/UnblendedCost": upfront,
            "lineItem/CurrencyCode": "USD",
            "pricing/term": "Reserved",
            "reservation/ReservationARN": arn,
            "reservation/StartTime": start_ts,
            "reservation/EndTime": end_ts,
            "reservation/TermLengthMonths": term,
            "resourceTags/user": json.dumps({}),
        })
        for d in range(1, 6):
            du_day = purchase_day + timedelta(days=d)
            if not _in_window(du_day):
                break
            # DIRTY DATA: the feed sometimes leaks a TermLengthMonths onto these
            # non-purchase lines. Only RIFee rows should carry a term (Task 0).
            stray_term = term if rng.random() < 0.4 else ""
            by_date[du_day].append({
                "bill/BillingPeriodStartDate": du_day.replace(day=1).isoformat(),
                "lineItem/UsageStartDate": f"{du_day.isoformat()}T00:00:00Z",
                "lineItem/UsageAccountId": account,
                "lineItem/LineItemType": "DiscountedUsage",
                "lineItem/ProductCode": product,
                "lineItem/UsageType": rng.choice(AWS_SERVICES[product]),
                "lineItem/UsageAmount": round(rng.uniform(1, 100), 4),
                "lineItem/UnblendedCost": 0.0,  # covered by the upfront RI
                "lineItem/CurrencyCode": "USD",
                "pricing/term": "Reserved",
                "reservation/ReservationARN": arn,
                "reservation/StartTime": start_ts,
                "reservation/EndTime": end_ts,
                "reservation/TermLengthMonths": stray_term,
                "resourceTags/user": json.dumps(_tags(rng)),
            })
    return by_date


def _write_aws(by_date: dict[date, list[dict]]) -> int:
    total = 0
    for day, rows in by_date.items():
        out_dir = RAW_DATA_DIR / "aws" / f"dt={day.isoformat()}"
        out_dir.mkdir(parents=True, exist_ok=True)
        with open(out_dir / "billing.csv", "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=AWS_HEADERS)
            writer.writeheader()
            writer.writerows(rows)
        total += len(rows)
    return total


# --------------------------------------------------------------------------- #
# GCP (billing-export-style NDJSON)
# --------------------------------------------------------------------------- #
def _gcp_labels(rng: random.Random) -> list[dict]:
    out = []
    if rng.random() > 0.15:
        out.append({"key": "team", "value": rng.choice(TEAMS)})
    if rng.random() > 0.25:
        out.append({"key": "env", "value": rng.choice(ENVS)})
    return out


def _build_gcp(rng: random.Random) -> dict[date, list[dict]]:
    by_date: dict[date, list[dict]] = {d: [] for d in _all_days()}

    for day in _all_days():
        ts = f"{day.isoformat()}T03:00:00Z"  # RFC3339 w/ offset; date is derived
        for project in GCP_PROJECTS:
            for service, skus in GCP_SERVICES.items():
                if rng.random() > 0.8:
                    continue
                by_date[day].append({
                    "billing_account_id": "01ABCD-2345EF-6789GH",
                    "project": {"id": project},
                    "service": {"description": service},
                    "sku": {"description": rng.choice(skus)},
                    "usage_start_time": ts,
                    "cost": round(rng.uniform(0.5, 300), 6),
                    "currency": "USD",
                    "cost_type": "regular",
                    "labels": _gcp_labels(rng),
                })

    # Committed-use-discount purchases: single upfront commitment line. GCP's
    # commitment term is exported and the pipeline already parses it.
    for offset, project, service, term, upfront in GCP_COMMITMENTS:
        day = START_DATE + timedelta(days=offset)
        by_date[day].append({
            "billing_account_id": "01ABCD-2345EF-6789GH",
            "project": {"id": project},
            "service": {"description": service},
            "sku": {"description": f"Commitment v1: {service} {term}-month"},
            "usage_start_time": f"{day.isoformat()}T03:00:00Z",
            "cost": round(upfront, 6),
            "currency": "USD",
            "cost_type": "commitment",
            "commitment_term_months": term,
            "commitment_start_date": day.isoformat(),
            "labels": [],
        })
    return by_date


def _write_gcp(by_date: dict[date, list[dict]]) -> int:
    total = 0
    for day, rows in by_date.items():
        out_dir = RAW_DATA_DIR / "gcp" / f"dt={day.isoformat()}"
        out_dir.mkdir(parents=True, exist_ok=True)
        with open(out_dir / "billing.ndjson", "w") as f:
            for row in rows:
                f.write(json.dumps(row) + "\n")
        total += len(rows)
    return total


def main() -> None:
    _reset_output()
    # Separate RNG streams so adding rows to one provider does not shift the
    # other provider's data.
    aws_total = _write_aws(_build_aws(random.Random(SEED)))
    gcp_total = _write_gcp(_build_gcp(random.Random(SEED + 1)))
    end = START_DATE + timedelta(days=NUM_DAYS - 1)
    print(f"Generated {NUM_DAYS} days ({START_DATE} .. {end}) into {RAW_DATA_DIR}")
    print(f"  aws: {aws_total} line items across {NUM_DAYS} CSV files")
    print(f"  gcp: {gcp_total} line items across {NUM_DAYS} NDJSON files")


if __name__ == "__main__":
    main()
