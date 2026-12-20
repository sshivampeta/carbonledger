# Changelog

## 0.1.0 (unreleased)

First version.

- Reads FOCUS 1.0+ exports (CSV, gzipped CSV, Parquet) from AWS, Azure and Google Cloud.
- Maps line items to vCPU-hours, GPU-hours, memory, storage and network, with a flagged spend-based fallback.
- Monte Carlo uncertainty: median and 90% interval for energy, operational, embodied and total emissions.
- Coefficients from Cloud Carbon Footprint; grid intensity from Google region data and Ember.
- CLI (`estimate`, `diff`, `sources`, `sample`), Python API, JSON schema, GitHub Action.
- CI: tests on Python 3.10-3.13 and the oldest supported numpy/pandas, 90% coverage floor, golden-output
  tests, ruff, mypy, pip-audit, CodeQL, Dependabot, pre-commit, and a tag-triggered release workflow
  with PyPI trusted publishing.
