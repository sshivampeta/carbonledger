"""Generate the synthetic FOCUS sample bill that ships with the package.

The bill is invented: one small team running a web app on AWS, a data pipeline on
Google Cloud and a few VMs on Azure for November 2026, one row per resource per day.
Prices are rounded list prices and only shape the spend-based fallback.
"""

from __future__ import annotations

import csv
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src" / "carbonledger" / "data" / "sample_focus.csv"

COLUMNS = [
    "BillingAccountId",
    "BillingPeriodStart",
    "BillingPeriodEnd",
    "ChargePeriodStart",
    "ChargePeriodEnd",
    "ChargeCategory",
    "ChargeDescription",
    "ProviderName",
    "PublisherName",
    "InvoiceIssuerName",
    "RegionId",
    "RegionName",
    "ServiceCategory",
    "ServiceName",
    "ResourceId",
    "ResourceType",
    "SkuId",
    "ConsumedQuantity",
    "ConsumedUnit",
    "PricingQuantity",
    "PricingUnit",
    "ListCost",
    "BilledCost",
    "EffectiveCost",
    "BillingCurrency",
]

# provider, region, category, service, description, unit, daily quantity, unit price
LINES = [
    (
        "AWS",
        "us-east-1",
        "Compute",
        "Amazon Elastic Compute Cloud",
        "$0.192 per On Demand Linux m5.xlarge Instance Hour",
        "Hours",
        72,
        0.192,
    ),
    (
        "AWS",
        "us-east-1",
        "Compute",
        "Amazon Elastic Compute Cloud",
        "$0.0832 per On Demand Linux t3.large Instance Hour",
        "Hours",
        24,
        0.0832,
    ),
    (
        "AWS",
        "eu-west-1",
        "Compute",
        "Amazon Elastic Compute Cloud",
        "$0.077 per On Demand Linux c6g.large Instance Hour",
        "Hours",
        48,
        0.077,
    ),
    (
        "AWS",
        "us-west-2",
        "Compute",
        "Amazon Elastic Compute Cloud",
        "$1.006 per On Demand Linux g5.xlarge Instance Hour",
        "Hours",
        8,
        1.006,
    ),
    (
        "AWS",
        "us-east-1",
        "Storage",
        "Amazon Elastic Compute Cloud",
        "$0.08 per GB-month of General Purpose (gp3) provisioned storage - US East (N. Virginia)",
        "GB-Months",
        500 / 30,
        0.08,
    ),
    (
        "AWS",
        "us-east-1",
        "Storage",
        "Amazon Simple Storage Service",
        "$0.023 per GB - first 50 TB / month of storage used",
        "GB-Months",
        2000 / 30,
        0.023,
    ),
    (
        "AWS",
        "us-east-1",
        "Networking",
        "Amazon Elastic Compute Cloud",
        "$0.090 per GB - first 10 TB / month data transfer out beyond the global free tier",
        "GB",
        40,
        0.09,
    ),
    (
        "AWS",
        "us-east-1",
        "Networking",
        "Amazon Virtual Private Cloud",
        "$0.045 per NAT Gateway Hour",
        "Hours",
        24,
        0.045,
    ),
    (
        "AWS",
        "us-east-1",
        "Compute",
        "AWS Lambda",
        "AWS Lambda - Total Compute - US East (N. Virginia)",
        "Lambda-GB-Seconds",
        90000,
        0.0000166667,
    ),
    (
        "AWS",
        "us-east-1",
        "Databases",
        "Amazon Relational Database Service",
        "$0.342 per RDS db.m5.large Multi-AZ instance hour running PostgreSQL",
        "Hours",
        24,
        0.342,
    ),
    (
        "Google Cloud",
        "us-central1",
        "Compute",
        "Compute Engine",
        "N2 Instance Core running in Americas",
        "Hours",
        16 * 24,
        0.031611,
    ),
    (
        "Google Cloud",
        "us-central1",
        "Compute",
        "Compute Engine",
        "N2 Instance Ram running in Americas",
        "GiB Hours",
        64 * 24,
        0.004237,
    ),
    (
        "Google Cloud",
        "europe-west4",
        "Compute",
        "Compute Engine",
        "Nvidia Tesla T4 GPU running in Netherlands",
        "Hours",
        6,
        0.35,
    ),
    (
        "Google Cloud",
        "us-central1",
        "Storage",
        "Compute Engine",
        "SSD backed PD Capacity",
        "GiB Months",
        1000 / 30,
        0.17,
    ),
    (
        "Google Cloud",
        "us",
        "Storage",
        "Cloud Storage",
        "Standard Storage US Multi-region",
        "GiB Months",
        5000 / 30,
        0.026,
    ),
    (
        "Google Cloud",
        "us-central1",
        "Networking",
        "Compute Engine",
        "Network Internet Data Transfer Out from Americas to Americas",
        "GiB",
        25,
        0.12,
    ),
    ("Google Cloud", "us-central1", "Analytics", "BigQuery", "Analysis", "Tebibytes", 0.05, 6.25),
    (
        "Microsoft",
        "westeurope",
        "Compute",
        "Virtual Machines",
        "Virtual Machines Dv3/DSv3 Series - D4 v3/D4s v3 - EU West",
        "Hours",
        48,
        0.23,
    ),
    (
        "Microsoft",
        "eastus",
        "Compute",
        "Virtual Machines",
        "Virtual Machines Ev5 Series - E8 v5 - US East",
        "Hours",
        24,
        0.504,
    ),
    (
        "Microsoft",
        "westeurope",
        "Storage",
        "Storage",
        "Premium SSD Managed Disks - P20 LRS - Disk",
        "GB/Month",
        512 / 30,
        0.15,
    ),
    ("Microsoft", "westeurope", "Storage", "Storage", "Hot LRS Data Stored - Blob", "GB/Month", 3000 / 30, 0.0208),
    (
        "Microsoft",
        "westeurope",
        "Networking",
        "Bandwidth",
        "Standard Data Transfer Out - Rtn Preference: MGN",
        "GB",
        15,
        0.087,
    ),
    ("Microsoft", "eastus", "Web", "Azure App Service", "Premium v3 P1v3 App - US East", "Hours", 24, 0.25),
]


def main() -> None:
    start = date(2026, 11, 1)
    rows = []
    for day in range(30):
        d0 = start + timedelta(days=day)
        d1 = d0 + timedelta(days=1)
        for i, (prov, region, cat, svc, desc, unit, qty, price) in enumerate(LINES):
            cost = round(qty * price, 6)
            issuer = {"AWS": "Amazon Web Services, Inc.", "Microsoft": "Microsoft", "Google Cloud": "Google"}[prov]
            rows.append(
                {
                    "BillingAccountId": {
                        "AWS": "000000000000",
                        "Microsoft": "sample-subscription",
                        "Google Cloud": "000000-000000-000000",
                    }[prov],
                    "BillingPeriodStart": "2026-11-01T00:00:00Z",
                    "BillingPeriodEnd": "2026-12-01T00:00:00Z",
                    "ChargePeriodStart": f"{d0.isoformat()}T00:00:00Z",
                    "ChargePeriodEnd": f"{d1.isoformat()}T00:00:00Z",
                    "ChargeCategory": "Usage",
                    "ChargeDescription": desc,
                    "ProviderName": prov,
                    "PublisherName": issuer,
                    "InvoiceIssuerName": issuer,
                    "RegionId": region,
                    "RegionName": region,
                    "ServiceCategory": cat,
                    "ServiceName": svc,
                    "ResourceId": f"sample-resource-{i:02d}",
                    "ResourceType": "",
                    "SkuId": f"SKU{i:04d}",
                    "ConsumedQuantity": round(qty, 6),
                    "ConsumedUnit": unit,
                    "PricingQuantity": round(qty, 6),
                    "PricingUnit": unit,
                    "ListCost": cost,
                    "BilledCost": cost,
                    "EffectiveCost": cost,
                    "BillingCurrency": "USD",
                }
            )
    with open(OUT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} rows to {OUT}")


if __name__ == "__main__":
    main()
