"""Golden-output tests: fixed bills must give the same numbers.

A failure here means a code or coefficient change moved the results. If that is
intended, run `python scripts/update_golden.py` and say why in the pull request.
"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from update_golden import CASES, snapshot  # noqa: E402

REL = 1e-6


def _compare(expected, actual, path=""):
    if isinstance(expected, dict):
        assert set(expected) == set(actual), f"{path}: keys differ"
        for k in expected:
            _compare(expected[k], actual[k], f"{path}/{k}")
    elif isinstance(expected, float):
        assert actual == pytest.approx(expected, rel=REL, abs=1e-12), path
    else:
        assert actual == expected, path


@pytest.mark.parametrize("name", sorted(CASES))
def test_golden(name):
    expected = json.loads((ROOT / "tests" / "golden" / f"{name}.json").read_text())
    actual = json.loads(json.dumps(snapshot(CASES[name])))
    _compare(expected, actual)
