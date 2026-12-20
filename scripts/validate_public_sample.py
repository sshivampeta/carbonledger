"""Run Carbonledger on the FinOps Foundation's public FOCUS sample and summarize coverage.

Usage: python scripts/validate_public_sample.py path/to/focus_sample_100000.csv.gz

The sample (https://github.com/FinOps-Open-Cost-and-Usage-Spec/FOCUS-Sample-Data,
CC BY 4.0) is anonymized, so there is no provider-reported footprint to compare with.
This checks parsing, usage mapping coverage, speed and the shape of the ranges.
"""

from __future__ import annotations

import sys
import time

from carbonledger import Settings, estimate, read_focus
from carbonledger.estimate import _usage_rows


def main(path: str) -> None:
    t0 = time.perf_counter()
    df = read_focus(path)
    t1 = time.perf_counter()
    e = estimate(df, Settings(samples=1000, seed=0))
    t2 = time.perf_counter()

    print(f"Rows: {len(df):,} ({(df['charge_category'] == 'usage').sum():,} usage rows)")
    print(f"Read: {t1 - t0:.1f}s, estimate: {t2 - t1:.1f}s\n")

    tot = e.totals()
    print("| Metric | Median | 90% interval | Point (central inputs) |")
    print("|---|---:|---|---:|")
    for k, r in tot.items():
        print(f"| {k} | {r['median']:.1f} | {r['low']:.1f} to {r['high']:.1f} | {r['point']:.1f} |")

    d = df.copy()
    d["_row"] = range(len(d))
    rows = _usage_rows(d)
    rows = rows[rows["cost"] > 0]
    print("\n| Provider | Usage spend | Mapped to physical usage | Spend-based fallback |")
    print("|---|---:|---:|---:|")
    for p, g in rows.groupby("provider"):
        total = g["cost"].sum()
        unm = g.loc[g["kind"] == "unmapped", "cost"].sum()
        print(f"| {p} | {total:,.2f} | {1 - unm / total:.0%} | {unm / total:.0%} |")

    print("\nTop unmapped spend:\n")
    top = rows[rows["kind"] == "unmapped"].groupby(["provider", "service", "unit"])["cost"].sum()
    for (p, s, u), c in top.sort_values(ascending=False).head(10).items():
        print(f"- {p} / {s} ({u}): {c:,.2f}")


if __name__ == "__main__":
    main(sys.argv[1])
