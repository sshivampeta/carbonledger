# Contributing

Thanks for helping. Bug reports, mapping gaps and coefficient corrections are the most useful contributions.

## Development

```
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,parquet]"
pre-commit install          # runs ruff, formatting and mypy before each commit
pytest -q --cov             # fails below 90% coverage
mypy
```

Changes go through pull requests; `main` requires the CI checks to pass.

## Golden-output tests

`tests/golden/` holds the expected results for two fixed bills. If your change is meant to move
the numbers (a new coefficient, a method fix), run `python scripts/update_golden.py`, commit the
new files, and explain the change in the pull request and in CHANGELOG.md. If it isn't meant to,
a golden-test failure means something changed by accident.

## Reporting a mapping gap

If a large share of your spend shows up as "unmapped", open an issue with the `ServiceName`,
`ConsumedUnit` and `ChargeDescription` of the lines (no account ids or costs needed).

## Changing coefficients

Coefficients are generated, not edited by hand:

1. `scripts/ccf_export/export.sh /path/to/cloud-carbon-footprint ccf.json` exports CCF's tables.
2. `python scripts/build_data.py --ccf ccf.json --ccf-commit <sha> --google region-carbon-info/data/yearly --owid owid-energy-data.csv`
   rebuilds `src/carbonledger/data/`.
3. Region pairings and overrides live in `data-src/regions.csv`.

Every source must have a license that allows redistribution. Data under AGPL or with no license
(for example the Teads EC2 dataset) can't be bundled.

## Test data

Use only public or synthetic billing data. Never commit a real bill.
