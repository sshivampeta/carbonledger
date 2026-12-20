import json
from pathlib import Path

import pytest

from carbonledger.cli import main

SCHEMA = Path(__file__).resolve().parents[1] / "schema" / "report-v1.schema.json"


def test_cli_markdown(capsys):
    assert main(["estimate", "--sample", "--samples", "100"]) == 0
    out = capsys.readouterr().out
    assert "## Carbonledger estimate" in out and "kgCO2e" in out


def test_cli_json_matches_schema(tmp_path, capsys):
    out = tmp_path / "r.json"
    assert main(["estimate", "--sample", "--samples", "100", "-f", "json", "-o", str(out)]) == 0
    report = json.loads(out.read_text())
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.validate(report, json.loads(SCHEMA.read_text()))
    assert report["breakdown"][0]["total_kgco2e"]["median"] >= report["breakdown"][-1]["total_kgco2e"]["median"]


def test_cli_csv(tmp_path):
    out = tmp_path / "r.csv"
    assert main(["estimate", "--sample", "--samples", "50", "-f", "csv", "-o", str(out), "--by", "provider"]) == 0
    head = out.read_text().splitlines()[0]
    assert head.startswith("provider,energy_kwh_low")


def test_cli_diff(tmp_path, capsys):
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    main(["estimate", "--sample", "--samples", "50", "-f", "json", "-o", str(a)])
    main(["estimate", "--sample", "--samples", "50", "-f", "json", "-o", str(b), "--cpu-utilization", "0.9"])
    capsys.readouterr()
    assert main(["diff", str(a), str(b)]) == 0
    assert "emissions change" in capsys.readouterr().out


def test_cli_errors(tmp_path, capsys):
    assert main(["estimate"]) == 2
    bad = tmp_path / "bad.csv"
    bad.write_text("a,b\n1,2\n")
    assert main(["estimate", str(bad)]) == 2
    assert "Not a FOCUS export" in capsys.readouterr().err
    assert main(["estimate", "--sample", "--cpu-utilization", "50"]) == 2


def test_sources(capsys):
    assert main(["sources"]) == 0
    assert "CC-BY-4.0" in capsys.readouterr().out
