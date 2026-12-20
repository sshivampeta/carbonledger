from pathlib import Path

import pytest

from carbonledger.cli import _sample_path
from carbonledger.focus import read_focus

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def sample_df():
    return read_focus(_sample_path())


@pytest.fixture(scope="session")
def public_df():
    return read_focus(FIXTURES / "focus_sample_slice.csv.gz")
