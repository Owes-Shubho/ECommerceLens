"""Data profiling: types, missing %, distinct counts, numeric stats, IQR outliers and duplicates.

profile_frame()   per-column profile of any DataFrame (uploads and /data/profile)
quality_report()  the data quality card: completeness, duplicates, outliers, rule checks and the
                  cleaning steps applied to the real dataset (/data/quality)
"""
from __future__ import annotations

import io

import pandas as pd

from .catalog import MAIN_TABLE_COLUMNS
from .schema import PII_COLUMNS


def _kind(s: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(s):
        return "boolean"
    if pd.api.types.is_numeric_dtype(s):
        return "number"
    sample = s.dropna().astype(str).head(50)
    if len(sample) and sample.str.match(r"^\d{4}-\d{2}-\d{2}").all():
        return "date"
    return "text"


def iqr_outliers(s: pd.Series) -> dict:
    """Outliers by the IQR rule: values below Q1 - 1.5*IQR or above Q3 + 1.5*IQR."""
    v = pd.to_numeric(s, errors="coerce").dropna().astype(float)
    q1, q3 = float(v.quantile(0.25)), float(v.quantile(0.75))
    iqr = q3 - q1
    lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    low, high = int((v < lo).sum()), int((v > hi).sum())
    n = low + high
    return {"q1": q1, "q3": q3, "iqr": iqr, "lower": lo, "upper": hi, "low": low, "high": high, "count": n,
            "pct": round(n / len(v) * 100, 2) if len(v) else 0.0}


def profile_frame(df: pd.DataFrame) -> dict:
    cols = []
    for name in df.columns:
        s = df[name]
        blank = int(s.isna().sum() + (s.astype(str).str.strip() == "").sum() if s.dtype == object else s.isna().sum())
        col = {"name": name, "type": _kind(s), "missing": blank, "missingPct": round(blank / len(df) * 100, 2) if len(df) else 0.0,
               "distinct": int(s.nunique(dropna=True)), "pii": name in PII_COLUMNS}
        if col["type"] == "number" and not pd.api.types.is_bool_dtype(s):
            d = s.describe()
            col["stats"] = {"min": float(d["min"]), "mean": float(d["mean"]), "max": float(d["max"]), "std": float(d["std"]) if pd.notna(d["std"]) else 0.0}
            if s.notna().sum() >= 4:
                col["outliers"] = iqr_outliers(s)
        cols.append(col)
    return {"rows": len(df), "columns": len(df.columns), "duplicateRows": int(df.duplicated().sum()), "profile": cols}


def profile_csv(raw: bytes, sample_rows: int = 20000) -> dict:
    df = pd.read_csv(io.BytesIO(raw), nrows=sample_rows, low_memory=False)
    out = profile_frame(df)
    header = list(df.columns)
    missing = [c for c in MAIN_TABLE_COLUMNS if c not in header]
    extra = [c for c in header if c not in MAIN_TABLE_COLUMNS]
    # Personal data is never echoed back: examples are omitted for PII columns.
    for c in out["profile"]:
        if not c["pii"]:
            ex = df[c["name"]].dropna()
            c["example"] = str(ex.iloc[0])[:40] if len(ex) else ""
    out["sampled"] = len(df) >= sample_rows
    out["schemaCheck"] = {"matchesMainTable": not missing, "missing": missing, "extra": extra, "expected": len(MAIN_TABLE_COLUMNS)}
    return out


# Why some columns are blank in the real data (shown on the quality card).
MISSING_REASONS = {
    "delivery_days": "Not delivered (cancelled, pending or returned)",
    "estimated_delivery_days": "Not delivered (cancelled, pending or returned)",
    "customer_rating": "No rating without a delivery",
    "review_sentiment": "No review without a delivery",
}
KEY_MEASURES = ["net_sales", "quantity", "discount_amount", "profit", "shipping_cost"]


def _table_quality(name: str, df: pd.DataFrame, key: str | None) -> dict:
    cells = df.shape[0] * df.shape[1]
    missing = int(df.isna().sum().sum())
    return {
        "name": name, "rows": len(df), "columns": df.shape[1],
        "missingCells": missing, "completenessPct": round(100 - missing / cells * 100, 2) if cells else 100.0,
        "duplicateRows": int(df.duplicated().sum()),
        "duplicateKeys": int(df[key].duplicated().sum()) if key and key in df.columns else 0,
    }


def quality_report() -> dict:
    """Everything the data quality card shows, computed on the loaded dataset."""
    from .loader import get_dataset

    ds = get_dataset()
    o = ds.orders.loc[:, [c for c in ds.orders.columns if not c.startswith(("is_outlier_", "check_"))]]
    tables = [_table_quality("orders", o, "order_id")]
    if ds.items is not None:
        tables.append(_table_quality("order_items", ds.items, None))
    tables.append(_table_quality("customers", ds.customers, "customer_id"))
    tables.append(_table_quality("products", ds.products, "product_id"))

    nulls = o.isna().sum()
    missing = [{"column": c, "nulls": int(n), "pct": round(n / len(o) * 100, 2), "reason": MISSING_REASONS.get(c, "")}
               for c, n in nulls[nulls > 0].sort_values(ascending=False).items()]
    outliers = [{"column": c, **iqr_outliers(o[c])} for c in KEY_MEASURES if c in o.columns]
    report = ds.report or {}
    checks = report.get("checks", [])
    rates = [t["completenessPct"] for t in tables] + [c["passRate"] for c in checks]
    dup = sum(t["duplicateRows"] + t["duplicateKeys"] for t in tables)
    rates.append(100 - dup / max(1, sum(t["rows"] for t in tables)) * 100)
    return {
        "source": ds.source,
        "builtAt": report.get("builtAt"),
        "dateRange": [ds.min_date, ds.max_date],
        "score": round(sum(rates) / len(rates), 1),
        "tables": tables,
        "missing": missing,
        "outliers": outliers,
        "checks": checks,
        "steps": report.get("steps", []),
        "piiRemoved": report.get("piiRemoved", []),
        "storage": {"format": "parquet" if ds.is_real else "in-memory demo", "loadMs": round(ds.load_ms, 1),
                    "files": report.get("files", {})},
    }
