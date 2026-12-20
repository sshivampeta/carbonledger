"""Estimate energy and emissions, with uncertainty, from normalized FOCUS usage.

The method follows Cloud Carbon Footprint's usage x coefficient approach and replaces
each fixed coefficient with a range. A Monte Carlo run draws every uncertain input,
computes the whole bill for each draw, and reports the median and a 90% interval.
Inputs that apply to the whole bill (CPU utilization, power model error, PUE) are drawn
once per run, so their errors add up across line items instead of cancelling out.
See METHOD.md for the full description and the ranges.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace

import numpy as np
import pandas as pd

from carbonledger import classify as C
from carbonledger.reference import coefficients, grid_for

PROVIDERS = ("aws", "azure", "gcp", "other")


@dataclass
class Settings:
    samples: int = 1000
    seed: int = 0
    interval: float = 0.90
    cpu_utilization: float | None = None  # fix utilization (0-1) instead of drawing it


@dataclass
class Estimate:
    """Result of an estimate run.

    groups: one row per (provider, region, service, month, kind, key) with static inputs.
    kwh, op_kg, emb_kg: arrays of shape (samples, groups) with per-draw results.
    point_*: deterministic estimate with every input at its central value.
    """

    groups: pd.DataFrame
    kwh: np.ndarray
    op_kg: np.ndarray
    emb_kg: np.ndarray
    point_kwh: np.ndarray
    point_op_kg: np.ndarray
    point_emb_kg: np.ndarray
    settings: Settings
    input_summary: dict = field(default_factory=dict)

    def quantiles(self, values: np.ndarray) -> dict[str, float]:
        lo = (1 - self.settings.interval) / 2
        q = np.quantile(values, [lo, 0.5, 1 - lo], axis=0)
        return {"low": float(q[0]), "median": float(q[1]), "high": float(q[2])}

    def breakdown(self, by: list[str]) -> pd.DataFrame:
        """Aggregate draws by the given group columns and summarize each aggregate."""
        g = self.groups
        keys = g[by].astype(str).agg("\x1f".join, axis=1) if by else pd.Series([""] * len(g))
        codes, uniques = pd.factorize(keys)
        k = len(uniques)

        def agg(m: np.ndarray) -> np.ndarray:
            out = np.zeros((k, m.shape[0]))
            np.add.at(out, codes, m.T)
            return out.T

        kwh, op, emb = agg(self.kwh), agg(self.op_kg), agg(self.emb_kg)
        pk = np.bincount(codes, weights=self.point_kwh, minlength=k)
        po = np.bincount(codes, weights=self.point_op_kg, minlength=k)
        pe = np.bincount(codes, weights=self.point_emb_kg, minlength=k)
        cost = np.bincount(codes, weights=g["cost"].to_numpy(), minlength=k)
        unm = np.bincount(codes, weights=(g["cost"] * (g["kind"] == C.UNMAPPED)).to_numpy(), minlength=k)
        lo = (1 - self.settings.interval) / 2
        qs = [lo, 0.5, 1 - lo]
        rows = []
        for i, u in enumerate(uniques):
            row = dict(zip(by, u.split("\x1f"), strict=True)) if by else {}
            for name, m, p in (
                ("energy_kwh", kwh, pk),
                ("operational_kgco2e", op, po),
                ("embodied_kgco2e", emb, pe),
                ("total_kgco2e", op + emb, po + pe),
            ):
                q = np.quantile(m[:, i], qs)
                row[f"{name}_low"], row[f"{name}_median"], row[f"{name}_high"] = q
                row[f"{name}_point"] = p[i]
            row["cost"] = cost[i]
            row["unmapped_cost"] = unm[i]
            rows.append(row)
        df = pd.DataFrame(rows)
        return df.sort_values("total_kgco2e_median", ascending=False).reset_index(drop=True)

    def totals(self) -> dict:
        tot = {}
        for name, m, p in (
            ("energy_kwh", self.kwh, self.point_kwh),
            ("operational_kgco2e", self.op_kg, self.point_op_kg),
            ("embodied_kgco2e", self.emb_kg, self.point_emb_kg),
            ("total_kgco2e", self.op_kg + self.emb_kg, self.point_op_kg + self.point_emb_kg),
        ):
            tot[name] = {**self.quantiles(m.sum(axis=1)), "point": float(p.sum())}
        return tot

    def coverage(self) -> dict:
        g = self.groups
        cost = float(g["cost"].clip(lower=0).sum())
        by_kind = g.groupby("kind")["cost"].sum().to_dict()
        unm = float(g.loc[g["kind"] == C.UNMAPPED, "cost"].clip(lower=0).sum())
        return {
            "cost_total": cost,
            "cost_by_kind": {k: float(v) for k, v in sorted(by_kind.items())},
            "unmapped_cost": unm,
            "mapped_cost_share": (1 - unm / cost) if cost > 0 else 0.0,
        }


# ---------------------------------------------------------------------------
# Building usage groups


def _usage_rows(df: pd.DataFrame) -> pd.DataFrame:
    usage = df[df["charge_category"] == "usage"]
    sig_cols = ["provider", "service", "category", "unit", "text"]
    sigs = usage[sig_cols].drop_duplicates()
    records = []
    for row in sigs.to_dict("records"):
        for u in C.classify(row["provider"], row["service"], row["category"], row["unit"], row["text"]):
            records.append(
                {
                    **row,
                    "kind": u.kind,
                    "factor": u.factor,
                    "key": u.key,
                    "instance": u.instance,
                    "table": u.provider_table,
                    "storage_class": u.storage_class,
                    "rep_lo": u.replication[0],
                    "rep_hi": u.replication[1],
                }
            )
    comp = pd.DataFrame.from_records(records)
    merged = usage.merge(comp, on=sig_cols, how="left")
    merged["qty"] = merged["quantity"] * merged["factor"]
    # A line split into several components (Lambda) keeps its cost on the first only.
    merged["cost"] = merged["cost"].where(~merged.duplicated(subset=["_row"], keep="first"), 0.0)
    return merged


def _instance_specs(provider: str, instance: str, table: str) -> dict:
    co = coefficients()
    spec = co["instances"].get(table or provider, {}).get(instance)
    if spec:
        return spec
    if instance and "." in instance:  # unknown AWS-style type: guess vCPUs from the size
        return {
            "vcpu": C.guess_vcpus_from_size(instance.split(".")[-1]),
            "memory_gb": None,
            "processors": [],
            "gpus": 0,
            "gpu_processors": [],
            "embodied_server_tco2e": None,
            "family_max_vcpu": None,
        }
    return {}


def _watts(provider: str, processors: list[str], gpu: bool = False) -> tuple[float, float]:
    co = coefficients()["providers"]
    p = co.get(provider) or co["aws"]
    mins = [p["min_watts"][x] for x in processors if x in p["min_watts"]]
    maxs = [p["max_watts"][x] for x in processors if x in p["max_watts"]]
    if mins and maxs:
        return float(np.mean(mins)), float(np.mean(maxs))
    if gpu:  # unknown GPU: middle of the GPU range in the table
        gpus = [v for k, v in p["max_watts"].items() if k.lower().startswith(("nvidia", "amd"))]
        gmins = [v for k, v in p["min_watts"].items() if k.lower().startswith(("nvidia", "amd"))]
        return float(np.median(gmins)), float(np.median(gpus))
    return float(p["min_watts_default"]), float(p["max_watts_default"])


def build_groups(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["_row"] = np.arange(len(df))
    rows = _usage_rows(df)
    keys = [
        "provider",
        "region",
        "service",
        "month",
        "kind",
        "key",
        "instance",
        "table",
        "storage_class",
        "rep_lo",
        "rep_hi",
    ]
    g = rows.groupby(keys, dropna=False, as_index=False).agg(
        qty=("qty", "sum"), cost=("cost", "sum"), lines=("qty", "size")
    )
    co = coefficients()
    lifespan = co["shared"]["server_lifespan_hours"]
    floor = co.get("embodied_host_vcpu_floor", 1)
    burst = co.get("aws_burstable_baseline", {})

    cols: dict[str, list] = {
        k: []
        for k in (
            "vcpu_hours",
            "min_w",
            "max_w",
            "gpu_hours",
            "gpu_min_w",
            "gpu_max_w",
            "mem_gbh",
            "excess_mem_gb_per_vcpu_ref",
            "storage_tbh",
            "network_gb",
            "baseline_util",
            "emb_g_per_vcpu_h",
            "grid",
            "grid_spread",
            "grid_source",
            "grid_region",
            "pue",
        )
    }
    for rec in g.to_dict("records"):
        r = SimpleNamespace(**{str(k): v for k, v in rec.items()})
        provider = r.provider if r.provider in co["providers"] else "aws"
        vcpu_h = gpu_h = mem = sto = net = 0.0
        mn = mx = gmn = gmx = 0.0
        excess = np.nan
        base = np.nan
        emb = np.nan
        if r.kind == C.COMPUTE:
            if r.instance:
                spec = _instance_specs(r.provider, r.instance, r.table)
                vcpu = float(spec.get("vcpu") or 2.0)
                vcpu_h = r.qty * vcpu
                mn, mx = _watts(provider, spec.get("processors", []))
                if spec.get("gpus"):
                    gpu_h = r.qty * spec["gpus"]
                    gmn, gmx = _watts(provider, spec.get("gpu_processors", []), gpu=True)
                if spec.get("memory_gb"):
                    excess = float(spec["memory_gb"]) / vcpu  # GB per vCPU, compared to a baseline later
                if r.instance in burst:
                    base = burst[r.instance]
                if spec.get("embodied_server_tco2e") and spec.get("family_max_vcpu"):
                    host = max(spec["family_max_vcpu"], floor)
                    emb = spec["embodied_server_tco2e"] * 1e6 / host / lifespan
            else:
                vcpu_h = r.qty
                procs = co.get("gcp_families", {}).get(r.key, []) if r.provider == "gcp" else []
                mn, mx = _watts(provider, procs)
                if r.provider == "gcp" and r.key in co.get("gcp_shared_core_baseline", {}):
                    base = co["gcp_shared_core_baseline"][r.key]
        elif r.kind == C.GPU:
            gpu_h = r.qty
            proc = co.get("gcp_accelerators", {}).get(r.key)
            gmn, gmx = _watts(provider, [proc] if proc else [], gpu=True)
        elif r.kind == C.MEMORY:
            mem = r.qty
        elif r.kind == C.STORAGE:
            sto = r.qty
        elif r.kind == C.NETWORK:
            net = r.qty
        gi = grid_for(r.provider, r.region)
        pcoef = co["providers"][provider]
        pue = pcoef["pue_by_region"].get(r.region, pcoef["pue"])
        for k, v in (
            ("vcpu_hours", vcpu_h),
            ("min_w", mn),
            ("max_w", mx),
            ("gpu_hours", gpu_h),
            ("gpu_min_w", gmn),
            ("gpu_max_w", gmx),
            ("mem_gbh", mem),
            ("excess_mem_gb_per_vcpu_ref", excess),
            ("storage_tbh", sto),
            ("network_gb", net),
            ("baseline_util", base),
            ("emb_g_per_vcpu_h", emb),
            ("grid", gi.gco2e_per_kwh),
            ("grid_spread", gi.spread),
            ("grid_source", gi.source),
            ("grid_region", f"{gi.provider}:{gi.region}"),
            ("pue", pue),
        ):
            cols[k].append(v)
    for k, v in cols.items():
        g[k] = v

    # Memory billed on its own line (Google Cloud RAM, Fargate, Lambda) is paired with the
    # vCPU-hours billed beside it, so only memory above the per-vCPU baseline is counted,
    # the same rule as for instance types (the CPU power figures already cover the rest).
    pair_cols = ["provider", "region", "service", "month"]
    paired = (
        g[(g["kind"] == C.COMPUTE) & (g["instance"] == "")]
        .groupby(pair_cols)["vcpu_hours"]
        .sum()
        .rename("paired_vcpu_hours")
    )
    g = g.merge(paired, left_on=pair_cols, right_index=True, how="left")
    g["paired_vcpu_hours"] = g["paired_vcpu_hours"].where(g["kind"] == C.MEMORY, 0.0).fillna(0.0)
    return g.reset_index(drop=True)


# ---------------------------------------------------------------------------
# Monte Carlo


def _loguniform(rng, lo, hi, size):
    return np.exp(rng.uniform(np.log(lo), np.log(hi), size))


def draw_parameters(rng: np.random.Generator, n: int, settings: Settings, grid_spreads: np.ndarray) -> dict:
    """Draw the uncertain inputs. Arrays have shape (n,) or (n, regions)."""
    co = coefficients()
    ref = np.array(co["embodied_g_per_vcpu_hour_reference"]["values"])
    if settings.cpu_utilization is not None:
        util = np.full(n, float(settings.cpu_utilization))
    else:
        util = rng.triangular(0.10, 0.50, 0.90, n)
    s = grid_spreads[None, :]
    return {
        "util": util,
        "gpu_util": rng.triangular(0.10, 0.50, 0.90, n),
        "cpu_power": rng.uniform(0.80, 1.20, n),
        "gpu_power": rng.uniform(0.80, 1.20, n),
        "mem_baseline_gb_per_vcpu": rng.uniform(2.0, 4.0, n),
        "mem_coef": co["shared"]["memory_kwh_per_gb_hour"] * _loguniform(rng, 1 / 1.5, 1.5, n),
        "ssd_coef": co["shared"]["ssd_wh_per_tb_hour"] / 1000 * _loguniform(rng, 0.5, 2.0, n),
        "hdd_coef": co["shared"]["hdd_wh_per_tb_hour"] / 1000 * _loguniform(rng, 0.5, 2.0, n),
        "storage_mix": rng.uniform(0, 1, n),
        "replication": rng.uniform(0, 1, n),
        "net_coef": _loguniform(rng, 0.0003, 0.003, n),
        "pue": rng.uniform(0.97, 1.06, n),
        "grid": np.exp(rng.uniform(-np.log1p(s), np.log1p(s), (n, s.shape[1]))),
        "emb_family": _loguniform(rng, 0.5, 2.0, n),
        "emb_ref": np.quantile(ref, rng.uniform(0.05, 0.95, n)),
        "lifespan": co["shared"]["server_lifespan_hours"] / (rng.uniform(4.0, 6.0, n) * 8760),
        "spend": _loguniform(rng, 0.25, 4.0, n),
    }


def central_parameters(settings: Settings, n_regions: int) -> dict:
    co = coefficients()
    one = np.ones(1)
    return {
        "util": one
        * (
            settings.cpu_utilization
            if settings.cpu_utilization is not None
            else co["shared"]["default_cpu_utilization"]
        ),
        "gpu_util": one * 0.5,
        "cpu_power": one,
        "gpu_power": one,
        "mem_baseline_gb_per_vcpu": one * 3.0,
        "mem_coef": one * co["shared"]["memory_kwh_per_gb_hour"],
        "ssd_coef": one * co["shared"]["ssd_wh_per_tb_hour"] / 1000,
        "hdd_coef": one * co["shared"]["hdd_wh_per_tb_hour"] / 1000,
        "storage_mix": one * 0.5,
        "replication": one * 0.5,
        "net_coef": one * co["shared"]["network_kwh_per_gb"],
        "pue": one,
        "grid": np.ones((1, n_regions)),
        "emb_family": one,
        "emb_ref": one * co["embodied_g_per_vcpu_hour_reference"]["median"],
        "lifespan": one,
        "spend": one,
    }


def _compute(g: pd.DataFrame, p: dict, region_idx: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (kWh, embodied kg, grid g/kWh), each of shape (draws, groups)."""

    def col(name):
        return g[name].to_numpy(dtype=float)[None, :]

    util = p["util"][:, None]
    base = col("baseline_util")
    # Burstable instances run near their baseline; use it instead of the drawn utilization.
    util_eff = np.where(np.isnan(base), util, base)
    cpu_w = (col("min_w") + util_eff * (col("max_w") - col("min_w"))) * p["cpu_power"][:, None]
    kwh = cpu_w * col("vcpu_hours") / 1000
    gpu_w = col("gpu_min_w") + p["gpu_util"][:, None] * (col("gpu_max_w") - col("gpu_min_w"))
    kwh = kwh + gpu_w * p["gpu_power"][:, None] * col("gpu_hours") / 1000

    # Memory billed separately, plus memory above a per-vCPU baseline on large-memory instances.
    ratio = col("excess_mem_gb_per_vcpu_ref")
    excess = np.where(
        np.isnan(ratio), 0.0, np.maximum(0.0, np.nan_to_num(ratio) - p["mem_baseline_gb_per_vcpu"][:, None])
    )
    billed = np.maximum(0.0, col("mem_gbh") - p["mem_baseline_gb_per_vcpu"][:, None] * col("paired_vcpu_hours"))
    mem_gbh = billed + excess * col("vcpu_hours")
    kwh = kwh + mem_gbh * p["mem_coef"][:, None]

    # Storage: SSD, HDD, or unknown (somewhere between the two).
    cls = g["storage_class"].to_numpy()
    mix = np.where(cls == "ssd", 1.0, np.where(cls == "hdd", 0.0, np.nan))[None, :]
    mix = np.where(np.isnan(mix), p["storage_mix"][:, None], mix)
    coef = mix * p["ssd_coef"][:, None] + (1 - mix) * p["hdd_coef"][:, None]
    rep = col("rep_lo") + p["replication"][:, None] * (col("rep_hi") - col("rep_lo"))
    kwh = kwh + col("storage_tbh") * coef * rep

    kwh = kwh + col("network_gb") * p["net_coef"][:, None]
    kwh = kwh * col("pue") * p["pue"][:, None]

    grid = col("grid") * p["grid"][:, region_idx]

    emb_g = col("emb_g_per_vcpu_h")
    emb = np.where(np.isnan(emb_g), p["emb_ref"][:, None], emb_g * p["emb_family"][:, None])
    emb_kg = col("vcpu_hours") * emb * p["lifespan"][:, None] / 1000
    return kwh, emb_kg, grid


def _spend_fallback(g: pd.DataFrame, kwh: np.ndarray, emb_kg: np.ndarray, spend: np.ndarray) -> None:
    """Fill unmapped line items in place, using the provider's kWh and embodied kg per dollar.

    The ratio comes from the same provider's mapped line items in the same draw, times a
    wide multiplier (0.25x to 4x), because the unmapped services may be far more or far
    less energy-intensive per dollar than compute and storage.
    """
    unm = (g["kind"] == C.UNMAPPED).to_numpy()
    if not unm.any():
        return
    cost = g["cost"].clip(lower=0).to_numpy()
    mapped = ~unm & (g["kind"] != C.SKIP).to_numpy() & (cost > 0)
    prov = g["provider"].to_numpy()
    for pv in np.unique(prov[unm]):
        sel = mapped & (prov == pv)
        if cost[sel].sum() <= 0:
            sel = mapped
        if cost[sel].sum() <= 0:
            continue
        kwh_per_usd = kwh[:, sel].sum(axis=1) / cost[sel].sum() * spend
        emb_per_usd = emb_kg[:, sel].sum(axis=1) / cost[sel].sum() * spend
        tgt = unm & (prov == pv)
        kwh[:, tgt] = kwh_per_usd[:, None] * cost[tgt][None, :]
        emb_kg[:, tgt] = emb_per_usd[:, None] * cost[tgt][None, :]


def estimate(df: pd.DataFrame, settings: Settings | None = None) -> Estimate:
    """Run the estimate on a normalized FOCUS frame (see carbonledger.focus.read_focus)."""
    settings = settings or Settings()
    g = build_groups(df)
    regions, region_idx = np.unique(g["grid_region"].to_numpy(), return_inverse=True)
    spreads = g.groupby("grid_region")["grid_spread"].first().reindex(regions).to_numpy()

    rng = np.random.default_rng(settings.seed)
    p = draw_parameters(rng, settings.samples, settings, spreads)
    c = central_parameters(settings, len(regions))
    results = []
    for params in (p, c):
        kwh, emb, grid = _compute(g, params, region_idx)
        _spend_fallback(g, kwh, emb, params["spend"])
        results.append((kwh, kwh * grid / 1000, emb))
    (kwh, op, emb), (pk, po, pe) = results

    summary = {
        "line_items": int(len(df)),
        "usage_line_items": int((df["charge_category"] == "usage").sum()),
        "providers": sorted(df["provider"].unique().tolist()),
        "months": sorted(df["month"].dropna().unique().tolist()),
    }
    return Estimate(
        groups=g,
        kwh=kwh,
        op_kg=op,
        emb_kg=emb,
        point_kwh=pk[0],
        point_op_kg=po[0],
        point_emb_kg=pe[0],
        settings=settings,
        input_summary=summary,
    )
