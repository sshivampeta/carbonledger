"""Command line interface: carbonledger estimate | diff | sources | sample."""

from __future__ import annotations

import argparse
import json
import sys
from importlib import resources
from pathlib import Path

from carbonledger._version import __version__

SAMPLE = "sample_focus.csv"


def _sample_path() -> Path:
    return Path(str(resources.files("carbonledger").joinpath("data", SAMPLE)))


def _write(text: str, out: str | None) -> None:
    if out and out != "-":
        Path(out).write_text(text, encoding="utf-8")
        print(f"Wrote {out}", file=sys.stderr)
    else:
        sys.stdout.write(text)


def cmd_estimate(a: argparse.Namespace) -> int:
    from carbonledger import report
    from carbonledger.estimate import Settings, estimate
    from carbonledger.focus import FocusError, read_focus

    if a.sample:
        path = _sample_path()
        print("Using the synthetic sample bill that ships with Carbonledger.", file=sys.stderr)
    elif a.file:
        path = Path(a.file)
    else:
        print("error: give a FOCUS export file, or --sample to try the built-in sample", file=sys.stderr)
        return 2
    if not path.exists():
        print(f"error: {path} not found", file=sys.stderr)
        return 2
    if a.cpu_utilization is not None and not 0 <= a.cpu_utilization <= 1:
        print("error: --cpu-utilization is a fraction between 0 and 1", file=sys.stderr)
        return 2
    try:
        df = read_focus(path)
    except FocusError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    by = [x.strip() for x in a.by.split(",") if x.strip()]
    bad = [x for x in by if x not in ("provider", "service", "region", "month", "kind")]
    if bad:
        print(f"error: unknown --by column(s): {', '.join(bad)}", file=sys.stderr)
        return 2
    result = estimate(df, Settings(samples=a.samples, seed=a.seed, cpu_utilization=a.cpu_utilization))
    name = path.name if a.sample else str(path)
    if a.format == "json":
        text = report.to_json(result, by, name)
    elif a.format == "csv":
        text = report.to_csv(result, by)
    else:
        text = report.to_markdown(result, by, top=a.top, source_file=name)
    _write(text, a.output)
    if a.json_output:
        Path(a.json_output).write_text(report.to_json(result, by, name), encoding="utf-8")
    return 0


def cmd_diff(a: argparse.Namespace) -> int:
    from carbonledger.report import diff_markdown

    before = json.loads(Path(a.before).read_text())
    after = json.loads(Path(a.after).read_text())
    _write(diff_markdown(before, after), a.output)
    return 0


def cmd_sources(a: argparse.Namespace) -> int:
    from carbonledger.reference import SOURCES, coefficients

    co = coefficients()
    for s in SOURCES:
        print(f"{s['name']}\n  license: {s['license']}\n  url: {s['url']}\n  used for: {s['used_for']}\n")
    print(f"Coefficients built {co.get('built')} from CCF commit {co['source']['commit'][:12]}.")
    return 0


def cmd_sample(a: argparse.Namespace) -> int:
    _write(_sample_path().read_text(encoding="utf-8"), a.output)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="carbonledger",
        description="Estimate cloud energy use and carbon emissions from a FOCUS billing export.",
    )
    p.add_argument("--version", action="version", version=f"carbonledger {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    e = sub.add_parser("estimate", help="estimate emissions for a FOCUS export")
    e.add_argument("file", nargs="?", help="FOCUS export: .csv, .csv.gz or .parquet")
    e.add_argument("--sample", action="store_true", help="use the built-in synthetic sample bill")
    e.add_argument("-f", "--format", choices=["markdown", "json", "csv"], default="markdown")
    e.add_argument("-o", "--output", help="write to this file instead of stdout")
    e.add_argument("--json-output", help="also write the JSON report to this file")
    e.add_argument(
        "--by",
        default="provider,service,region,month",
        help="breakdown columns, from provider,service,region,month,kind",
    )
    e.add_argument("--samples", type=int, default=1000, help="Monte Carlo draws (default 1000)")
    e.add_argument("--seed", type=int, default=0, help="random seed, for reproducible output")
    e.add_argument(
        "--cpu-utilization", type=float, help="average CPU utilization (0-1) if you know it; narrows the range"
    )
    e.add_argument("--top", type=int, default=15, help="rows in the Markdown table")
    e.set_defaults(func=cmd_estimate)

    d = sub.add_parser("diff", help="compare two JSON reports")
    d.add_argument("before")
    d.add_argument("after")
    d.add_argument("-o", "--output")
    d.set_defaults(func=cmd_diff)

    s = sub.add_parser("sources", help="list data sources and their licenses")
    s.set_defaults(func=cmd_sources)

    sm = sub.add_parser("sample", help="print the synthetic sample FOCUS bill")
    sm.add_argument("-o", "--output")
    sm.set_defaults(func=cmd_sample)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
