import numpy as np
import pytest

from carbonledger import Settings, estimate
from carbonledger.reference import coefficients, grid_for


def test_sample_runs_and_ranges_are_ordered(sample_df):
    e = estimate(sample_df, Settings(samples=300))
    t = e.totals()
    for k, r in t.items():
        assert r["low"] < r["median"] < r["high"], k
        assert r["low"] > 0
    assert t["total_kgco2e"]["median"] == pytest.approx(
        t["operational_kgco2e"]["median"] + t["embodied_kgco2e"]["median"], rel=0.15
    )
    assert e.coverage()["mapped_cost_share"] > 0.9


def test_seed_is_reproducible(sample_df):
    a = estimate(sample_df, Settings(samples=200, seed=7)).totals()
    b = estimate(sample_df, Settings(samples=200, seed=7)).totals()
    assert a == b


def test_known_utilization_narrows_range(sample_df):
    wide = estimate(sample_df, Settings(samples=500)).totals()["energy_kwh"]
    narrow = estimate(sample_df, Settings(samples=500, cpu_utilization=0.5)).totals()["energy_kwh"]
    assert (narrow["high"] - narrow["low"]) < (wide["high"] - wide["low"])


def test_point_estimate_matches_hand_calculation(sample_df):
    """One m5.xlarge for one hour in us-east-1, all inputs at central values."""
    df = sample_df[sample_df["text"].str.contains("m5.xlarge")].head(1).copy()
    df["quantity"] = 1.0
    e = estimate(df, Settings(samples=10))
    co = coefficients()
    aws = co["providers"]["aws"]
    procs = co["instances"]["aws"]["m5.xlarge"]["processors"]
    mn = np.mean([aws["min_watts"][p] for p in procs])
    mx = np.mean([aws["max_watts"][p] for p in procs])
    watts = mn + 0.5 * (mx - mn)
    kwh = 4 * watts / 1000 * aws["pue"]  # 4 vCPUs
    # 16 GB is 4 GB per vCPU; the central memory baseline is 3 GB per vCPU, so 1 GB/vCPU is extra.
    kwh += 4 * (4 - 3.0) * co["shared"]["memory_kwh_per_gb_hour"] * aws["pue"]
    assert e.point_kwh.sum() == pytest.approx(kwh, rel=1e-6)
    g = grid_for("aws", "us-east-1").gco2e_per_kwh
    assert e.point_op_kg.sum() == pytest.approx(kwh * g / 1000, rel=1e-6)


def test_public_focus_sample(public_df):
    e = estimate(public_df, Settings(samples=200))
    t = e.totals()
    assert t["total_kgco2e"]["median"] > 0
    cov = e.coverage()
    assert 0.5 < cov["mapped_cost_share"] <= 1
    b = e.breakdown(["provider"])
    assert set(b["provider"]) >= {"aws", "azure"}


def test_grid_fallbacks():
    assert grid_for("gcp", "us-central1").source == "google"
    assert grid_for("aws", "us-east-1").source == "google-proxy"
    assert grid_for("aws", "eu-west-1").source == "ember-country"
    assert grid_for("azure", "westus3").source == "ccf-nerc"
    assert grid_for("gcp", "us").region == "us"
    assert grid_for("other", "mars-north-1").region == "world"
