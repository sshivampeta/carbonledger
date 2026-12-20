"""Build the data files that ship inside the carbonledger package.

Inputs (all openly licensed, see src/carbonledger/data/SOURCES.md):
  --ccf      JSON from scripts/ccf_export/export.sh (Cloud Carbon Footprint, Apache 2.0)
  --ccf-commit  the CCF git commit the JSON came from
  --google   directory of yearly CSVs from GoogleCloudPlatform/region-carbon-info (Apache 2.0)
  --owid     owid-energy-data.csv from owid/energy-data (Ember data, CC BY 4.0)
  --regions  data-src/regions.csv (this repository)

Outputs, written to src/carbonledger/data/:
  coefficients.json   power, memory, storage, network, PUE and embodied coefficients
  grid_intensity.csv  one location-based grid intensity per provider region, with its source
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
from datetime import date
from pathlib import Path
from statistics import median

import pandas as pd

OUT = Path(__file__).resolve().parents[1] / "src" / "carbonledger" / "data"

# Uncertainty spread s for each grid intensity source. The estimator draws a multiplier
# log-uniformly from [1/(1+s), 1+s], so s=0.25 means roughly -20% to +25%.
# Country averages are wider than a metro-level figure because a large country can
# hold grids with very different intensity (for example Alberta vs Quebec).
SPREAD = {
    "google": 0.10,
    "google-proxy": 0.15,
    "ember-country": 0.25,
    "ccf-nerc": 0.25,
    "ember-aggregate": 0.40,
}


# CCF splits a server's embodied emissions over the largest instance in the family. For
# small families (t3 tops out at 8 vCPUs) that charges a whole server to 8 vCPUs, which
# overstates embodied emissions by 5-10x. Carbonledger assumes a host has at least this
# many vCPUs.
HOST_VCPU_FLOOR = 48


def _strip_family(t: str) -> str:
    return re.sub(r"^(db|cache|ml)\.", "", t)


def build_coefficients(ccf: dict, commit: str) -> dict:
    out: dict = {
        "source": {
            "name": "Cloud Carbon Footprint",
            "url": "https://github.com/cloud-carbon-footprint/cloud-carbon-footprint",
            "commit": commit,
            "license": "Apache-2.0",
            "notice": "Cloud Carbon Footprint, (c) 2021 Thoughtworks, Inc.",
        },
        "providers": {},
        "instances": {},
    }
    consts = {
        "aws": ccf["aws"]["AWS_CLOUD_CONSTANTS"],
        "gcp": ccf["gcp"]["GCP_CLOUD_CONSTANTS"],
        "azure": ccf["azure"]["AZURE_CLOUD_CONSTANTS"],
    }
    shared = consts["aws"]
    out["shared"] = {
        "memory_kwh_per_gb_hour": shared["MEMORY_COEFFICIENT"],
        "ssd_wh_per_tb_hour": shared["SSDCOEFFICIENT"],
        "hdd_wh_per_tb_hour": shared["HDDCOEFFICIENT"],
        "network_kwh_per_gb": shared["NETWORKING_COEFFICIENT"],
        "server_lifespan_hours": shared["SERVER_EXPECTED_LIFESPAN"],
        "default_cpu_utilization": shared["AVG_CPU_UTILIZATION_2020"] / 100,
    }
    for p, c in consts.items():
        min_w = c["MIN_WATTS_BY_COMPUTE_PROCESSOR"]
        max_w = c["MAX_WATTS_BY_COMPUTE_PROCESSOR"]
        out["providers"][p] = {
            "min_watts": min_w,
            "max_watts": max_w,
            "min_watts_default": c.get("MIN_WATTS_AVG", c.get("MIN_WATTS_MEDIAN")),
            "max_watts_default": c.get("MAX_WATTS_AVG", c.get("MAX_WATTS_MEDIAN")),
            "pue": c["PUE_AVG"],
            "pue_by_region": c.get("PUE_TRAILING_TWELVE_MONTH", {}),
            "replication_factors": c.get("REPLICATION_FACTORS", {}),
        }

    # AWS instances
    aws = ccf["aws"]
    procs = aws["INSTANCE_TYPE_COMPUTE_PROCESSOR_MAPPING"]
    gpus = aws["GPU_INSTANCES_TYPES"]
    gpu_procs = aws["INSTANCE_TYPE_GPU_PROCESSOR_MAPPING"]
    inst: dict = {}
    for family, sizes in aws["EC2_INSTANCE_TYPES"].items():
        family_max = max(v[0] for v in sizes.values())
        for size, v in sizes.items():
            name = f"{family}.{size}"
            inst[name] = {
                "vcpu": v[0],
                "memory_gb": v[1],
                "processors": procs.get(name, []),
                "gpus": gpus.get(name, 0),
                "gpu_processors": gpu_procs.get(name, []),
                "embodied_server_tco2e": v[2] if len(v) > 2 and v[2] else None,
                "family_max_vcpu": family_max,
            }
    for table in ("RDS_INSTANCE_TYPES", "CACHE_NODE_TYPES", "REDSHIFT_INSTANCE_TYPES", "MSK_INSTANCE_TYPES"):
        for name, vcpu in aws[table].items():
            if name in inst:
                continue
            base = inst.get(_strip_family(name), {})
            inst[name] = {
                "vcpu": vcpu,
                "memory_gb": base.get("memory_gb"),
                "processors": base.get("processors", []),
                "gpus": 0,
                "gpu_processors": [],
                "embodied_server_tco2e": base.get("embodied_server_tco2e"),
                "family_max_vcpu": base.get("family_max_vcpu"),
            }
    out["instances"]["aws"] = dict(sorted(inst.items()))
    out["aws_burstable_baseline"] = {k: v / 100 for k, v in aws["BURSTABLE_INSTANCE_BASELINE_UTILIZATION"].items()}

    # Azure virtual machines
    az = ccf["azure"]
    procs = az["INSTANCE_TYPE_COMPUTE_PROCESSOR_MAPPING"]
    gpus = az["GPU_VIRTUAL_MACHINE_TYPES"]
    gpu_procs = az["GPU_VIRTUAL_MACHINE_TYPE_PROCESSOR_MAPPING"]
    inst = {}
    for series, sizes in az["VIRTUAL_MACHINE_TYPE_SERIES_MAPPING"].items():
        family_max = max(v[0] for v in sizes.values())
        for name, v in sizes.items():
            inst[name.lower()] = {
                "name": name,
                "vcpu": v[0],
                "memory_gb": v[1] if len(v) > 1 else None,
                "processors": procs.get(name, []),
                "gpus": gpus.get(name, 0),
                "gpu_processors": gpu_procs.get(name, []),
                "embodied_server_tco2e": v[2] if len(v) > 2 and v[2] else None,
                "family_max_vcpu": family_max,
                "series": series,
            }
    out["instances"]["azure"] = dict(sorted(inst.items()))

    # Google Cloud bills cores and RAM separately, so only family -> processor is needed.
    gcp = ccf["gcp"]
    out["gcp_families"] = gcp["INSTANCE_TYPE_COMPUTE_PROCESSOR_MAPPING"]
    out["gcp_accelerators"] = gcp["GCP_ACCELERATOR_TYPE_TO_GPU_PROCESSOR"]
    shared_core = gcp["SHARED_CORE_PROCESSORS_BASELINE_UTILIZATION"]
    out["gcp_shared_core_baseline"] = {k: v / 100 for k, v in shared_core.items()}

    # Reference distribution of embodied emissions per vCPU-hour (g CO2e), one value per
    # instance family, used for instances with no family-level figure (all of GCP).
    per_family: dict[str, float] = {}
    hours = out["shared"]["server_lifespan_hours"]
    for p in ("aws", "azure"):
        for name, v in out["instances"][p].items():
            if v["embodied_server_tco2e"] and v["family_max_vcpu"]:
                fam = v.get("series") or name.split(".")[0]
                host = max(v["family_max_vcpu"], HOST_VCPU_FLOOR)
                per_family[f"{p}:{fam}"] = v["embodied_server_tco2e"] * 1e6 / host / hours
    vals = sorted(per_family.values())
    out["embodied_host_vcpu_floor"] = HOST_VCPU_FLOOR
    out["embodied_g_per_vcpu_hour_reference"] = {
        "values": [round(x, 5) for x in vals],
        "median": round(median(vals), 5),
        "note": "One value per AWS/Azure instance family, from CCF server embodied figures "
        "(4-year life). Used as a distribution when an instance has no family figure.",
    }
    return out


def build_grid(google_dir: Path, owid_csv: Path, regions_csv: Path, ccf: dict) -> list[dict]:
    yearly = sorted(google_dir.glob("*.csv"))
    gyear = int(yearly[-1].stem)
    g = pd.read_csv(yearly[-1])
    gcol = [c for c in g.columns if c.startswith("Grid carbon intensity")][0]
    google = {r["Google Cloud Region"]: (r["Location"], float(r[gcol])) for _, r in g.iterrows()}

    o = pd.read_csv(owid_csv, usecols=["country", "year", "iso_code", "carbon_intensity_elec"])
    o = o.dropna(subset=["carbon_intensity_elec"])
    latest = o.sort_values("year").groupby("country").tail(1)
    ember_iso = {
        r.iso_code: (r.country, int(r.year), float(r.carbon_intensity_elec))
        for r in latest.itertuples()
        if isinstance(r.iso_code, str)
    }
    ember_name = {r.country: (int(r.year), float(r.carbon_intensity_elec)) for r in latest.itertuples()}
    nerc = ccf["core"]["US_NERC_REGIONS_EMISSIONS_FACTORS"]

    rows: list[dict] = []

    def add(provider, region, location, value, source, year, note="", spread=None):
        rows.append(
            {
                "provider": provider,
                "region": region,
                "location": location,
                "gco2e_per_kwh": round(value, 2),
                "source": source,
                "year": year,
                "spread": float(spread) if spread else SPREAD[source],
                "note": note,
            }
        )

    for region, (loc, val) in sorted(google.items()):
        add("gcp", region, loc, val, "google", gyear)

    text = "\n".join(line for line in regions_csv.read_text().splitlines() if not line.startswith("#"))
    for r in csv.DictReader(io.StringIO(text)):
        if r["grid_proxy"]:
            loc, val = google[r["grid_proxy"]]
            add(
                r["provider"],
                r["region"],
                r["location"],
                val,
                "google-proxy",
                gyear,
                f"Google Cloud {r['grid_proxy']} ({loc}), same metro area or grid zone",
            )
        elif r["country"] == "USA" and r["us_nerc"]:
            add(
                r["provider"],
                r["region"],
                r["location"],
                nerc[r["us_nerc"]] * 1e6,
                "ccf-nerc",
                "",
                f"NERC {r['us_nerc']} average from Cloud Carbon Footprint (EPA eGRID)",
            )
        else:
            name, year, val = ember_iso[r["country"]]
            add(
                r["provider"],
                r["region"],
                r["location"],
                val,
                "ember-country",
                year,
                f"{name} average",
                r.get("spread"),
            )

    # Aggregates for multi-regions and unknown regions.
    for key, name in [
        ("world", "World"),
        ("eu", "European Union (27)"),
        ("asia", "Asia"),
        ("us", "United States"),
        ("europe", "Europe"),
        ("north-america", "North America"),
    ]:
        year, val = ember_name[name]
        add("any", key, name, val, "ember-aggregate", year, f"Ember aggregate: {name}")
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ccf", type=Path, required=True)
    ap.add_argument("--ccf-commit", required=True)
    ap.add_argument("--google", type=Path, required=True)
    ap.add_argument("--owid", type=Path, required=True)
    ap.add_argument("--regions", type=Path, default=Path(__file__).resolve().parents[1] / "data-src" / "regions.csv")
    a = ap.parse_args()

    ccf = json.loads(a.ccf.read_text())
    coeffs = build_coefficients(ccf, a.ccf_commit)
    coeffs["built"] = date.today().isoformat()
    (OUT / "coefficients.json").write_text(json.dumps(coeffs, indent=1, sort_keys=False) + "\n")

    rows = build_grid(a.google, a.owid, a.regions, ccf)
    with open(OUT / "grid_intensity.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(
        f"wrote {len(coeffs['instances']['aws'])} AWS and {len(coeffs['instances']['azure'])} Azure "
        f"instance types, {len(rows)} grid intensity rows"
    )


if __name__ == "__main__":
    main()
