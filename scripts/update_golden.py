"""Regenerate the golden-output files in tests/golden/.

Run this only when a change to the method or the coefficients is meant to change results,
and explain the change in the pull request and CHANGELOG.md.

    python scripts/update_golden.py
"""

from __future__ import annotations

import json
from pathlib import Path

from carbonledger import Settings, estimate, read_focus
from carbonledger.cli import _sample_path

ROOT = Path(__file__).resolve().parents[1]
CASES = {
    "sample_bill": _sample_path(),
    "public_focus_slice": ROOT / "tests" / "fixtures" / "focus_sample_slice.csv.gz",
}
SETTINGS = Settings(samples=1000, seed=0)


def snapshot(path: Path) -> dict:
    e = estimate(read_focus(path), SETTINGS)
    by_provider = e.breakdown(["provider", "kind"])
    cols = [c for c in by_provider.columns if c.endswith(("_low", "_median", "_high", "_point"))]
    return {
        "settings": {"samples": SETTINGS.samples, "seed": SETTINGS.seed},
        "totals": e.totals(),
        "mapped_cost_share": e.coverage()["mapped_cost_share"],
        "by_provider_kind": {
            f"{r['provider']}/{r['kind']}": {c: float(r[c]) for c in cols} for _, r in by_provider.iterrows()
        },
    }


def main() -> None:
    for name, path in CASES.items():
        out = ROOT / "tests" / "golden" / f"{name}.json"
        out.write_text(json.dumps(snapshot(path), indent=1, sort_keys=True) + "\n")
        print(f"wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
