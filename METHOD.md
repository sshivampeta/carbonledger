# Estimation method (v0.1)

Carbonledger estimates the electricity used by the cloud resources on a bill and the emissions from
generating that electricity (operational, location-based scope 2), plus a share of the emissions from
manufacturing the servers (embodied, scope 3). It follows the usage-times-coefficient approach of
[Cloud Carbon Footprint](https://www.cloudcarbonfootprint.org/docs/methodology) (CCF) and replaces each
fixed coefficient with a range, so that every result carries an uncertainty interval.

## 1. From line items to physical usage

Each FOCUS usage line (`ChargeCategory = Usage`) is mapped from its `ConsumedUnit`, `ServiceName`,
`ServiceCategory` and descriptive text (`ChargeDescription`, `SkuPriceDetails` and provider `x_` columns)
to one of these kinds. Credits, taxes, purchases and adjustments are left out.

| Kind | Unit | How it is recognized |
|---|---|---|
| Compute | vCPU-hours | An instance type in the text (AWS `m5.xlarge`, Azure `D4 v3`, Google `N2 Instance Core`) on an hourly line, or a vCPU-hour / vCore-hour / OCPU-hour unit. vCPUs per instance come from the CCF instance tables. |
| GPU | GPU-hours | GPUs on an instance type, or a Google `... GPU running` line. |
| Memory | GB-hours | GB-hour and GB-second units (Google RAM, Fargate, Lambda). |
| Storage | TB-hours | GB-month, byte-second and Azure managed-disk tiers (P30 = 1,024 GiB). |
| Network | GB | GB units whose text describes data transfer. Inbound transfer is skipped (counted by the sender). |
| Unmapped | spend | Anything else: requests, plans, load balancers, gateways, marketplace products. |

AWS Lambda GB-seconds are split into memory and compute (1,769 MB = 1 vCPU, as AWS documents).
An AWS instance type missing from the tables still counts as compute, with vCPUs guessed from its size.

## 2. Energy

| Component | Formula | Central value | Range in the Monte Carlo run |
|---|---|---|---|
| CPU | vCPU-hours x (min W + u x (max W - min W)) | CCF watts per vCPU for the instance's processors; u = 50% | u ~ triangular(10%, 50%, 90%) unless `--cpu-utilization` is given; watts x uniform(0.8, 1.2) |
| Burstable instances | as CPU, with u = the instance's baseline | CCF baselines (t3.large = 30%) | watts range only |
| GPU | GPU-hours x (idle W + u x (max W - idle W)) | CCF GPU watts; u = 50% | u ~ triangular(10%, 50%, 90%); watts x uniform(0.8, 1.2) |
| Memory | GB-hours above a baseline x 0.000392 kWh/GB-h | baseline 3 GB per vCPU | baseline ~ uniform(2, 4) GB/vCPU; coefficient x log-uniform(1/1.5, 1.5) |
| Storage | TB-hours x Wh/TB-h x replication | SSD 1.2, HDD 0.65 Wh/TB-h (CCF) | each x log-uniform(0.5, 2); unknown media drawn between HDD and SSD; replication drawn in its range |
| Network | GB x kWh/GB | 0.001 kWh/GB (CCF) | log-uniform(0.0003, 0.003) |
| Facility | IT energy x PUE | AWS 1.135, Azure 1.185, Google 1.10 or regional (CCF) | x uniform(0.97, 1.06) |

**Memory baseline.** CCF's CPU power figures (from SPECpower) already include the memory a typical
server carries. Like CCF, Carbonledger counts only memory above a per-vCPU baseline. Memory billed on its
own line (Google RAM, Fargate, Lambda) is paired with the vCPU-hours billed beside it in the same
service, region and month, so the same rule applies.

**Replication.** Storage is stored more than once. Ranges: object storage 3 to 6 copies, block and file
storage 2 to 3, snapshots and backups 3, geo-redundant 6, one-zone 2, unknown 1 to 3.

## 3. Operational emissions

Energy x location-based grid intensity of the region (annual average, gCO2e/kWh). Sources, in order:

1. **Google Cloud regions:** Google's published grid intensity per region
   ([region-carbon-info](https://github.com/GoogleCloudPlatform/region-carbon-info), latest year).
   Range: x[1/1.10, 1.10].
2. **AWS and Azure regions in the same metro area or grid zone as a Google region** (for example AWS
   `us-east-1` and Google `us-east4`, both in Northern Virginia): Google's value for that region.
   Range: x[1/1.15, 1.15]. The pairing is listed in [data-src/regions.csv](data-src/regions.csv).
3. **Other US regions:** CCF's NERC region averages (from EPA eGRID). Range: x[1/1.25, 1.25].
4. **Other regions:** the country's annual average from Ember (via Our World in Data), latest year.
   Range: x[1/1.25, 1.25], wider where the country average is a poor guide (Calgary: x[1/3, 3]).
5. **Multi-regions and unknown regions:** Ember aggregates (US, EU, Asia, World). Range: x[1/1.4, 1.4].

## 4. Embodied emissions

vCPU-hours x embodied gCO2e per vCPU-hour, where per vCPU-hour = server embodied emissions / host vCPUs /
server lifetime in hours.

- Server embodied emissions per instance family come from CCF's tables (AWS and Azure).
  Range: x log-uniform(0.5, 2).
- **Host vCPUs.** CCF divides by the largest instance in the family. For small families (`t3` tops out at
  8 vCPUs) that charges a whole server to 8 vCPUs and overstates embodied emissions 5 to 10 times.
  Carbonledger uses at least 48 host vCPUs.
- Where no family figure exists (all Google Cloud machine types, Lambda, vCPU-hour units), a value is
  drawn from the distribution of all AWS and Azure family values (5th to 95th percentile; median
  0.61 gCO2e per vCPU-hour).
- Lifetime: CCF assumes 4 years; providers now report 5 to 6 years. Drawn uniformly from 4 to 6 years.
- Not yet covered: embodied emissions of storage, network and GPU hardware.

## 5. Spend-based fallback

Unmapped line items get the same provider's kWh per dollar and embodied kgCO2e per dollar from the mapped
line items in the same draw, times log-uniform(0.25, 4), then the region's grid intensity. The share of
spend handled this way is reported as coverage, so readers can see how much of the result rests on it.

## 6. Uncertainty

The run draws all inputs 1,000 times (set with `--samples`) and computes the whole bill for each draw.
Reported values are the median and the 5th and 95th percentiles of the draws (a 90% interval).

Inputs that describe the method rather than one resource (CPU utilization, the power model, PUE, storage
and network coefficients, lifetime) are drawn once per run and shared by every line item, so their errors
do not cancel out across a large bill. Grid intensity is drawn separately for each region. This treats the
inputs as independent of each other, which is a simplification.

The **point** estimate sets every input to its central value and is close to what CCF reports for the same
usage. It is not the median of the draws, because several ranges are skewed.

## 7. What is not included

- Market-based accounting (renewable energy purchases, certificates).
- Hourly or marginal grid intensity.
- Water use and other environmental impacts.
- Embodied emissions other than compute.
- Energy for managed services beyond the spend-based fallback.

## Sources

- Cloud Carbon Footprint methodology and coefficients: <https://www.cloudcarbonfootprint.org/docs/methodology>
- Google Cloud region carbon data: <https://cloud.google.com/sustainability/region-carbon>
- Ember yearly electricity data: <https://ember-energy.org/data/yearly-electricity-data/>
- Our World in Data energy dataset: <https://github.com/owid/energy-data>
- Software Carbon Intensity specification (embodied share formula): <https://sci.greensoftware.foundation/>
