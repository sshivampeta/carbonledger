"""Access to the coefficient and grid-intensity data shipped with the package."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources


def _open(name: str):
    return resources.files("carbonledger").joinpath("data", name).open("r", encoding="utf-8")


@lru_cache(maxsize=1)
def coefficients() -> dict:
    with _open("coefficients.json") as f:
        return json.load(f)


@dataclass(frozen=True)
class GridIntensity:
    provider: str
    region: str
    location: str
    gco2e_per_kwh: float
    source: str
    year: str
    spread: float
    note: str


@lru_cache(maxsize=1)
def grid_table() -> dict[tuple[str, str], GridIntensity]:
    out: dict[tuple[str, str], GridIntensity] = {}
    with _open("grid_intensity.csv") as f:
        for r in csv.DictReader(f):
            g = GridIntensity(
                provider=r["provider"],
                region=r["region"],
                location=r["location"],
                gco2e_per_kwh=float(r["gco2e_per_kwh"]),
                source=r["source"],
                year=r["year"],
                spread=float(r["spread"]),
                note=r["note"],
            )
            out[(g.provider, g.region)] = g
    return out


# Multi-region and global region ids, mapped to an Ember aggregate.
_AGGREGATES = {
    "us": "us",
    "eu": "eu",
    "europe": "europe",
    "asia": "asia",
    "global": "world",
    "nam1": "us",
    "nam4": "us",
    "eur4": "eu",
    "eur3": "eu",
    "asia1": "asia",
    "unitedstates": "us",
    "northamerica": "north-america",
}


def grid_for(provider: str, region: str | None) -> GridIntensity:
    """Grid intensity for a provider region, falling back to wider aggregates."""
    t = grid_table()
    r = (region or "").strip().lower().replace(" ", "")
    if (provider, r) in t:
        return t[(provider, r)]
    if r in _AGGREGATES:
        return t[("any", _AGGREGATES[r])]
    for p in ("aws", "azure", "gcp"):
        if (p, r) in t:
            return t[(p, r)]
    return t[("any", "world")]


SOURCES = [
    {
        "name": "Cloud Carbon Footprint coefficients",
        "used_for": "CPU and GPU power per processor, memory, storage and network energy, PUE, "
        "replication factors, instance specs and server embodied emissions",
        "license": "Apache-2.0",
        "url": "https://github.com/cloud-carbon-footprint/cloud-carbon-footprint",
        "attribution": "Cloud Carbon Footprint, (c) 2021 Thoughtworks, Inc.",
    },
    {
        "name": "Google Cloud region carbon data (region-carbon-info)",
        "used_for": "Grid carbon intensity per Google Cloud region, and for AWS/Azure regions in the same metro area",
        "license": "Apache-2.0",
        "url": "https://github.com/GoogleCloudPlatform/region-carbon-info",
        "attribution": "Google LLC",
    },
    {
        "name": "Ember yearly electricity data, via Our World in Data",
        "used_for": "Country and aggregate grid carbon intensity",
        "license": "CC-BY-4.0",
        "url": "https://github.com/owid/energy-data",
        "attribution": "Ember (2026); Our World in Data. Licensed under CC BY 4.0.",
    },
]
