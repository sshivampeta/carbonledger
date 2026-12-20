# Validation log

## 2026-12-20: public FOCUS sample (v0.1.0)

Input: `FOCUS-1.0/focus_sample_100000.csv.gz` from the FinOps Foundation's
[FOCUS-Sample-Data](https://github.com/FinOps-Open-Cost-and-Usage-Spec/FOCUS-Sample-Data) (CC BY 4.0):
100,000 anonymized line items, mostly AWS with some Azure and Oracle, September 2024.

Command: `python scripts/validate_public_sample.py focus_sample_100000.csv.gz` (seed 0, 1,000 draws).

The sample is anonymized, so no provider-reported footprint exists to compare against. This run checks
parsing, mapping coverage, speed and the shape of the ranges, not accuracy.

Rows: 100,000 (99,453 usage rows)
Read and estimate took about 1 second on a small cloud VM.

| Metric | Median | 90% interval | Point (central inputs) |
|---|---:|---|---:|
| energy_kwh | 176.9 | 126.8 to 236.1 | 169.7 |
| operational_kgco2e | 55.9 | 39.5 to 75.9 | 53.9 |
| embodied_kgco2e | 12.3 | 6.8 to 22.6 | 14.9 |
| total_kgco2e | 69.1 | 50.8 to 91.9 | 68.8 |

| Provider | Usage spend | Mapped to physical usage | Spend-based fallback |
|---|---:|---:|---:|
| aws | 2,166.68 | 92% | 8% |
| azure | 802.90 | 77% | 23% |
| gcp | 0.02 | 1% | 99% |
| other | 22.44 | 86% | 14% |

Top unmapped spend:

- azure / Azure App Service (Hours): 47.52
- aws / Datadog (Units): 40.32
- azure / Microsoft.Fabric (Hours): 28.88
- aws / Amazon Elastic Compute Cloud (Hours): 27.86
- aws / Amazon Virtual Private Cloud (Hours): 26.17
- aws / AmazonCloudWatch (GB): 25.35
- azure / Virtual Network (Hours): 20.63
- azure / Azure Kubernetes Service (Hours): 13.54
- aws / Amazon Elastic File System (GB): 12.45
- aws / Elastic Load Balancing (Hours): 11.38

Notes:

- The sample has only two Google Cloud rows, so Google mapping is tested on the synthetic sample and unit tests.
- "Datadog" is an AWS Marketplace product billed through AWS; it falls back to spend.
- Azure App Service plans, AWS NAT gateways, VPC endpoints and load balancers are billed per hour with no
  instance type. They are the largest unmapped items and the next mapping targets.

## Issues found in upstream data

- **CCF Google Cloud machine table.** The second column of `MACHINE_FAMILY_TO_MACHINE_TYPE_MAPPING` is
  labeled "scope3 emissions (mt CO2e)" but holds values such as 1,000 and 3,700, which can't be tonnes per
  server. Carbonledger does not use it; Google machine types use the AWS/Azure distribution instead.
- **CCF embodied share for small families.** CCF divides server embodied emissions by the largest instance
  in the family, which overstates embodied emissions 5 to 10 times for burstable and small families.
  Carbonledger uses at least 48 host vCPUs.
- **CCF status.** CCF had about 110 commits between December 2025 and April 2026 (Node 24 updates, new
  regions and emission factors, a release on 2026-04-23), then none through December 2026.

## Still to do for the paper

- End-to-end comparison against provider-reported figures (AWS Sustainability console, Google Carbon
  Footprint, Azure emissions data) for a known workload.
- Sensitivity analysis: which inputs drive the interval width.
