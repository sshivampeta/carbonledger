# Carbonledger

Estimate the energy use and carbon emissions of your cloud bill, with honest uncertainty ranges.

Carbonledger reads a [FOCUS](https://focus.finops.org/) billing export from AWS, Azure or Google Cloud
and reports kWh and kgCO2e per provider, service, region and month. Every number comes with a low and
a high, because the inputs (server power, CPU utilization, grid intensity, hardware lifetime) are not
known exactly. It needs no cloud credentials, no database and no dashboard: one file in, one report out.

```
pip install git+https://github.com/sshivampeta/carbonledger
carbonledger estimate --sample
```

(Not on PyPI yet. Once it is, `pip install carbonledger` will work.)

```
## Carbonledger estimate

Estimated emissions: **84.5 (62.9 to 111.4) kgCO2e** (median, with a 90% interval),
from **212.9 (156.4 to 282.1) kWh**.
```

> Status: v0.1, alpha. The method and the coefficient files will change as they are validated.
> Read [METHOD.md](METHOD.md) before using the numbers for reporting.

## Quick start

1. Export a FOCUS file from your cloud console:
   - **AWS:** Billing and Cost Management > Data Exports > create a "FOCUS 1.0" export to S3.
   - **Azure:** Cost Management > Exports > "Cost and usage details (FOCUS)".
   - **Google Cloud:** create Google's FOCUS view on your BigQuery billing export, then save a query result as CSV.
2. Run Carbonledger on it:

```
carbonledger estimate focus-export.csv.gz                  # Markdown summary
carbonledger estimate focus-export.csv.gz -f json -o report.json
carbonledger estimate focus-export.csv.gz -f csv --by service,month
carbonledger estimate focus-export.parquet                 # needs: pip install "carbonledger[parquet]"
```

If you know your average CPU utilization, pass it (`--cpu-utilization 0.3`); the range narrows.

## What you get

- **Energy (kWh)** and **emissions (kgCO2e)**, split into operational emissions (electricity, location
  based, scope 2) and embodied emissions (manufacturing of the servers, scope 3).
- A **median and a 90% interval** for every total and every row, from a Monte Carlo run, plus a
  **point** estimate with every input at its central value (close to what Cloud Carbon Footprint reports).
- **Coverage:** how much of your spend was mapped to physical usage (vCPU-hours, GB-hours, TB-hours, GB
  transferred), and how much fell back to a spend-based estimate with a wide range.
- Output as Markdown, CSV, or JSON that follows a published [schema](schema/report-v1.schema.json).

## Python

```python
from carbonledger import Settings, estimate, read_focus

e = estimate(read_focus("focus-export.csv.gz"), Settings(samples=2000, seed=1))
print(e.totals()["total_kgco2e"])   # {'low': ..., 'median': ..., 'high': ..., 'point': ...}
df = e.breakdown(["service", "month"])
```

## GitHub Action

```yaml
- uses: sshivampeta/carbonledger@main
  with:
    package: git+https://github.com/sshivampeta/carbonledger   # until the PyPI release
    focus-file: exports/focus-latest.csv.gz
    baseline-report: reports/last-month.json   # optional: show the change
    comment-on-pr: "false"
```

The summary goes to the job summary. Outputs: `total-kgco2e`, `total-kgco2e-low`, `total-kgco2e-high`,
`report-path`.

## How it works

For each FOCUS line item, Carbonledger works out the physical usage behind it (for example, 720 hours of an
`m5.xlarge` is 2,880 vCPU-hours on Skylake or Cascade Lake processors), multiplies by power coefficients,
the data center's PUE and the local grid's carbon intensity, and adds a share of the servers' manufacturing
emissions. Each coefficient is a range rather than a single value. See [METHOD.md](METHOD.md).

The coefficients live in versioned data files, separate from the code, so they can be reviewed and cited.
Run `carbonledger sources` to list them.

| Data | Used for | License |
|---|---|---|
| [Cloud Carbon Footprint](https://github.com/cloud-carbon-footprint/cloud-carbon-footprint) coefficients | Power per processor, memory, storage, network, PUE, instance specs, embodied emissions | Apache 2.0 |
| [Google region-carbon-info](https://github.com/GoogleCloudPlatform/region-carbon-info) | Grid intensity for Google Cloud regions, and AWS/Azure regions in the same metro area | Apache 2.0 |
| [Ember](https://ember-energy.org/) yearly electricity data, via [Our World in Data](https://github.com/owid/energy-data) | Grid intensity by country | CC BY 4.0 |

## Limits of v0.1

- Location-based emissions only; no market-based accounting (renewable energy certificates).
- Embodied emissions cover compute (vCPU-hours) only, not storage or network hardware.
- Managed services billed by request, plan or unit (load balancers, NAT gateways, App Service plans,
  monitoring) use a spend-based fallback, flagged in the coverage section.
- Grid intensity is an annual average. Hourly matching is not supported.
- Native (non-FOCUS) exports such as the AWS CUR are not read yet.

## Contributing and citing

Issues and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). If you use Carbonledger,
add yourself to [ADOPTERS.md](ADOPTERS.md). To cite it, use [CITATION.cff](CITATION.cff).

Licensed under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for third-party data attributions.
