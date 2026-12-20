"""Read FOCUS billing exports (CSV, gzipped CSV or Parquet) into a normalized frame."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

# Columns Carbonledger reads. FOCUS 1.0 to 1.2 names, plus the provider-specific
# x_ columns that carry the instance type when the description does not.
TEXT_COLUMNS = [
    "ChargeDescription",
    "SkuPriceDetails",
    "x_UsageType",
    "x_SkuMeterName",
    "x_SkuDescription",
    "x_SkuDetails",
    "ResourceType",
    "SkuMeter",
]

PROVIDER_ALIASES = {
    "aws": "aws",
    "amazon web services": "aws",
    "amazon web services, inc.": "aws",
    "microsoft": "azure",
    "microsoft azure": "azure",
    "azure": "azure",
    "google cloud": "gcp",
    "google cloud platform": "gcp",
    "google": "gcp",
    "gcp": "gcp",
}


class FocusError(ValueError):
    pass


def normalize_provider(name: object) -> str:
    if not isinstance(name, str):
        return "other"
    return PROVIDER_ALIASES.get(name.strip().lower(), "other")


def read_focus(path: str | Path) -> pd.DataFrame:
    """Load a FOCUS export and return the columns the estimator needs.

    The returned frame has: provider, region, service, category, charge_category,
    unit, quantity, cost, month and text (descriptions joined for pattern matching).
    """
    path = Path(path)
    name = path.name.lower()
    if name.endswith(".parquet") or name.endswith(".pq"):
        try:
            df = pd.read_parquet(path)
        except ImportError as e:  # pragma: no cover - depends on optional extra
            raise FocusError("Reading Parquet needs pyarrow: pip install 'carbonledger[parquet]'") from e
    else:
        df = pd.read_csv(path, low_memory=False, dtype=str, keep_default_na=True, na_values=["NULL", ""])
    return normalize(df)


def _col(df: pd.DataFrame, *names: str) -> pd.Series | None:
    for n in names:
        if n in df.columns:
            return df[n]
    return None


def normalize(df: pd.DataFrame) -> pd.DataFrame:
    missing = [c for c in ("ConsumedQuantity", "ConsumedUnit") if c not in df.columns]
    if missing:
        raise FocusError(
            f"Not a FOCUS export: missing column(s) {', '.join(missing)}. Carbonledger reads FOCUS 1.0 or later."
        )
    provider = _col(df, "ServiceProviderName", "ProviderName", "PublisherName")
    n = len(df)
    out = pd.DataFrame(index=df.index)
    out["provider"] = provider.map(normalize_provider) if provider is not None else "other"
    region = _col(df, "RegionId", "RegionName")
    out["region"] = region.fillna("").astype(str).str.strip().str.lower() if region is not None else ""
    svc = _col(df, "ServiceName")
    out["service"] = svc.fillna("Unknown").astype(str) if svc is not None else "Unknown"
    cat = _col(df, "ServiceCategory")
    out["category"] = cat.fillna("").astype(str) if cat is not None else ""
    cc = _col(df, "ChargeCategory")
    out["charge_category"] = cc.fillna("usage").astype(str).str.lower() if cc is not None else "usage"
    out["unit"] = df["ConsumedUnit"].fillna("").astype(str)
    out["quantity"] = pd.to_numeric(df["ConsumedQuantity"], errors="coerce").fillna(0.0)

    # Amortized cost (EffectiveCost) when present and non-zero, else the invoiced cost.
    # Cost is used only to report coverage and for the spend-based fallback.
    cost = None
    for c in ("EffectiveCost", "BilledCost", "ListCost"):
        if c in df.columns:
            v = pd.to_numeric(df[c], errors="coerce")
            cost = v if cost is None else cost.where(cost.notna() & (cost != 0), v)
    out["cost"] = cost.fillna(0.0) if cost is not None else 0.0

    start = _col(df, "ChargePeriodStart", "BillingPeriodStart")
    if start is not None:
        out["month"] = start.astype(str).str.slice(0, 7)
    else:
        out["month"] = "unknown"

    parts = [df[c].fillna("").astype(str) for c in TEXT_COLUMNS if c in df.columns]
    text = parts[0] if parts else pd.Series([""] * n, index=df.index)
    for p in parts[1:]:
        text = text + " | " + p
    out["text"] = text.str.lower()
    return out.reset_index(drop=True)
