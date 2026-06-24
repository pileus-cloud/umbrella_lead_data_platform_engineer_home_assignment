"""Cross-cloud normalization mappings.

Each provider names services and charge types differently. The unified model
collapses them onto a common vocabulary so cross-cloud queries are possible.
"""
from __future__ import annotations

DEFAULT_SERVICE = "Other"
DEFAULT_CHARGE = "Other"

# provider-native service name -> unified service category
AWS_SERVICE_CATEGORY = {
    "AmazonEC2": "Compute",
    "AWSLambda": "Compute",
    "AmazonRDS": "Database",
    "AmazonS3": "Storage",
    "AmazonVPC": "Networking",
}
GCP_SERVICE_CATEGORY = {
    "Compute Engine": "Compute",
    "Cloud SQL": "Database",
    "Cloud Storage": "Storage",
    "BigQuery": "Analytics",
    "Networking": "Networking",
}

# provider-native charge type -> unified charge category
AWS_CHARGE_CATEGORY = {
    "Usage": "Usage",
    "DiscountedUsage": "Usage",
    "RIFee": "Commitment",
    "Tax": "Tax",
    "Credit": "Credit",
    "Refund": "Credit",
}
GCP_CHARGE_CATEGORY = {
    "regular": "Usage",
    "commitment": "Commitment",
    "tax": "Tax",
    "adjustment": "Credit",
}


def sql_case(column: str, mapping: dict[str, str], default: str) -> str:
    """Render a SQL CASE expression for a static string->string mapping.

    Values are hard-coded constants (no user input), so inlining them is safe.
    """
    whens = " ".join(f"WHEN '{k}' THEN '{v}'" for k, v in mapping.items())
    return f"CASE {column} {whens} ELSE '{default}' END"
