"""Render an Estimate as JSON, CSV or Markdown, and compare two JSON reports."""

from __future__ import annotations

import io
import json
from datetime import datetime, timezone

import pandas as pd

from carbonledger._version import __version__
from carbonledger.estimate import Estimate
from carbonledger.reference import SOURCES, coefficients

SCHEMA_URL = "https://github.com/sshivampeta/carbonledger/blob/main/schema/report-v1.schema.json"
DEFAULT_BY = ["provider", "service", "region", "month"]
METRICS = ["energy_kwh", "operational_kgco2e", "embodied_kgco2e", "total_kgco2e"]


def _range(row: pd.Series | dict, name: str) -> dict:
    return {
        "low": float(row[f"{name}_low"]),
        "median": float(row[f"{name}_median"]),
        "high": float(row[f"{name}_high"]),
        "point": float(row[f"{name}_point"]),
    }


def to_dict(e: Estimate, by: list[str] | None = None, source_file: str | None = None) -> dict:
    by = by or DEFAULT_BY
    b = e.breakdown(by)
    co = coefficients()
    return {
        "$schema": SCHEMA_URL,
        "schema_version": "1.0",
        "generator": {"name": "carbonledger", "version": __version__},
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "input": {"file": source_file, **e.input_summary},
        "method": {
            "samples": e.settings.samples,
            "seed": e.settings.seed,
            "interval": e.settings.interval,
            "cpu_utilization": e.settings.cpu_utilization,
            "scope": "Location-based operational emissions (scope 2) and embodied emissions of "
            "compute hardware (scope 3). Market-based accounting is not included.",
            "coefficients": {"ccf_commit": co["source"]["commit"], "built": co.get("built")},
        },
        "totals": e.totals(),
        "coverage": e.coverage(),
        "group_by": by,
        "breakdown": [
            {
                **{k: r[k] for k in by},
                **{m: _range(r, m) for m in METRICS},
                "cost": float(r["cost"]),
                "unmapped_cost": float(r["unmapped_cost"]),
            }
            for _, r in b.iterrows()
        ],
        "data_sources": SOURCES,
    }


def to_json(e: Estimate, by: list[str] | None = None, source_file: str | None = None) -> str:
    return json.dumps(to_dict(e, by, source_file), indent=2) + "\n"


def to_csv(e: Estimate, by: list[str] | None = None) -> str:
    b = e.breakdown(by or DEFAULT_BY)
    buf = io.StringIO()
    b.to_csv(buf, index=False, float_format="%.6g")
    return buf.getvalue()


def _fmt(x: float) -> str:
    if x == 0:
        return "0"
    if abs(x) >= 1000:
        return f"{x:,.0f}"
    if abs(x) >= 10:
        return f"{x:.1f}"
    if abs(x) >= 0.1:
        return f"{x:.2f}"
    return f"{x:.2g}"


def _rng(d: dict) -> str:
    return f"{_fmt(d['median'])} ({_fmt(d['low'])} to {_fmt(d['high'])})"


def to_markdown(e: Estimate, by: list[str] | None = None, top: int = 15, source_file: str | None = None) -> str:
    d = to_dict(e, by, source_file)
    t = d["totals"]
    cov = d["coverage"]
    pct = int(round(e.settings.interval * 100))
    lines = [
        "## Carbonledger estimate",
        "",
        f"Estimated emissions: **{_rng(t['total_kgco2e'])} kgCO2e** "
        f"(median, with a {pct}% interval), from **{_rng(t['energy_kwh'])} kWh**.",
        "",
        "| | Median | Low | High |",
        "|---|---:|---:|---:|",
    ]
    for label, key in (
        ("Energy (kWh)", "energy_kwh"),
        ("Operational (kgCO2e)", "operational_kgco2e"),
        ("Embodied (kgCO2e)", "embodied_kgco2e"),
        ("Total (kgCO2e)", "total_kgco2e"),
    ):
        r = t[key]
        lines.append(f"| {label} | {_fmt(r['median'])} | {_fmt(r['low'])} | {_fmt(r['high'])} |")
    lines += [
        "",
        f"Mapped to physical usage: {cov['mapped_cost_share']:.0%} of spend. The other "
        f"{_fmt(cov['unmapped_cost'])} in spend uses a spend-based fallback with a wide range.",
        "",
        f"### Top {min(top, len(d['breakdown']))} by emissions",
        "",
        "| " + " | ".join(x.capitalize() for x in d["group_by"]) + " | kgCO2e (median) | Range | Cost |",
        "|" + "---|" * len(d["group_by"]) + "---:|---:|---:|",
    ]
    for r in d["breakdown"][:top]:
        tc = r["total_kgco2e"]
        lines.append(
            "| "
            + " | ".join(str(r[k]) or "-" for k in d["group_by"])
            + f" | {_fmt(tc['median'])} | {_fmt(tc['low'])} to {_fmt(tc['high'])} | {_fmt(r['cost'])} |"
        )
    lines += [
        "",
        f"<sub>Carbonledger {__version__}. Location-based scope 2 plus embodied compute emissions. "
        f"{e.settings.samples} Monte Carlo draws. Data: Cloud Carbon Footprint (Apache 2.0), "
        "Google region carbon data (Apache 2.0), Ember via Our World in Data (CC BY 4.0).</sub>",
        "",
    ]
    return "\n".join(lines)


def diff_markdown(before: dict, after: dict) -> str:
    """Compare two JSON reports (for example main branch vs a pull request)."""
    tb, ta = before["totals"]["total_kgco2e"], after["totals"]["total_kgco2e"]
    delta = ta["median"] - tb["median"]
    pct = (delta / tb["median"] * 100) if tb["median"] else float("inf")
    sign = "+" if delta >= 0 else ""
    lines = [
        "## Carbonledger: emissions change",
        "",
        f"Total: **{_fmt(tb['median'])} -> {_fmt(ta['median'])} kgCO2e** "
        f"({sign}{_fmt(delta)} kgCO2e, {sign}{pct:.0f}%).",
        "",
    ]
    by = after.get("group_by", DEFAULT_BY)

    def keyed(rep):
        return {tuple(r.get(k) for k in by): r["total_kgco2e"]["median"] for r in rep["breakdown"]}

    kb, ka = keyed(before), keyed(after)
    changes = sorted(((k, ka.get(k, 0.0) - kb.get(k, 0.0)) for k in set(kb) | set(ka)), key=lambda x: -abs(x[1]))
    changes = [c for c in changes if abs(c[1]) > 0][:10]
    if changes:
        lines += [
            "| " + " | ".join(x.capitalize() for x in by) + " | Change (kgCO2e) |",
            "|" + "---|" * len(by) + "---:|",
        ]
        for k, v in changes:
            lines.append("| " + " | ".join(str(x) for x in k) + f" | {'+' if v >= 0 else ''}{_fmt(v)} |")
        lines.append("")
    return "\n".join(lines)
