"""Loads the dataset once per process.

DATA_SOURCE (in .env):
    auto     the cleaned Parquet files in data/processed if they exist, otherwise the demo sample
    parquet  the cleaned Parquet files only (build them with `python -m data.cleaner`)
    demo     the generated sample that matches the frontend's demo data

Parquet was chosen over CSV for storage: the files are 3–10x smaller, keep column types
(no re-parsing dates and numbers), and load in well under a second. See docs/data-layer.md.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import pandas as pd

from config import Config

# Copy-on-write: derived frames never share writable memory with the loaded tables, so nothing
# (including LLM-written code in the sandbox) can change the data by accident.
pd.set_option("mode.copy_on_write", True)
log = logging.getLogger("analytics.data")
TABLES = ("orders", "order_items", "customers", "products")


@dataclass(frozen=True)
class Dataset:
    orders: pd.DataFrame
    customers: pd.DataFrame
    products: pd.DataFrame
    min_date: str
    max_date: str
    source: str  # "parquet" or "demo"
    items: pd.DataFrame | None = None  # one row per product line (real data only)
    report: dict | None = None  # cleaning_report.json (real data only)
    load_ms: float = 0.0
    files: dict = field(default_factory=dict)

    @property
    def is_real(self) -> bool:
        return self.source == "parquet"


class DataNotBuilt(RuntimeError):
    """Raised when DATA_SOURCE=parquet but data/processed has not been built."""


def _tidy_types(df: pd.DataFrame) -> pd.DataFrame:
    """Nullable integer columns become plain int64, or float64 when they contain blanks,
    so pandas maths and JSON output behave the same as with the demo data."""
    for c in df.columns:
        if str(df[c].dtype) == "Int64":
            df[c] = df[c].astype("float64") if df[c].isna().any() else df[c].astype("int64")
        elif str(df[c].dtype) == "boolean":
            df[c] = df[c].fillna(False).astype(bool)
    return df


def parquet_ready(folder: str | Path | None = None) -> bool:
    d = Path(folder or Config.PROCESSED_DIR)
    return all((d / f"{t}.parquet").exists() for t in TABLES)


def load_parquet(folder: str | Path | None = None) -> Dataset:
    """Read the four cleaned tables and the cleaning report from `folder`."""
    d = Path(folder or Config.PROCESSED_DIR)
    if not parquet_ready(d):
        raise DataNotBuilt(f"No cleaned data in {d}. Run `python -m data.cleaner` in analytics-service first.")
    t0 = time.perf_counter()
    frames = {t: _tidy_types(pd.read_parquet(d / f"{t}.parquet")) for t in TABLES}
    load_ms = (time.perf_counter() - t0) * 1000
    report_path = d / "cleaning_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else None
    orders = frames["orders"]
    log.info("Loaded real data from %s in %.0f ms (%s orders)", d, load_ms, f"{len(orders):,}")
    return Dataset(
        orders=orders, customers=frames["customers"], products=frames["products"], items=frames["order_items"],
        min_date=str(orders["order_date"].min()), max_date=str(orders["order_date"].max()),
        source="parquet", report=report, load_ms=load_ms,
        files={t: (d / f"{t}.parquet").stat().st_size for t in TABLES},
    )


def load_demo() -> Dataset:
    from .demo import generate

    t0 = time.perf_counter()
    d = generate()
    orders = d["orders"]
    return Dataset(
        orders=orders, customers=d["customers"], products=d["products"],
        min_date=str(orders["order_date"].min()), max_date=str(orders["order_date"].max()),
        source="demo", load_ms=(time.perf_counter() - t0) * 1000,
    )


@lru_cache(maxsize=1)
def get_dataset() -> Dataset:
    src = Config.DATA_SOURCE
    if src == "demo":
        return load_demo()
    if src == "parquet":
        return load_parquet()
    if src != "auto":
        raise ValueError(f"DATA_SOURCE must be auto, parquet or demo, not {src!r}")
    if parquet_ready():
        return load_parquet()
    log.warning("data/processed is empty: using demo data. Run `python -m data.cleaner` to use the real dataset.")
    return load_demo()
