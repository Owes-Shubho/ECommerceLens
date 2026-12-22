"""Builds the cleaned, anonymised dataset from data/raw into analytics-service/processed (Parquet).

Run from the analytics-service folder:

    python -m data.cleaner

Inputs (data/raw, never modified):
    ecommerce_sales_customer_analytics_150k.csv   one row per order (138,116 rows, 46 columns)
    order_items.csv                                one row per product line (397,569 rows)
    customer_master.csv                            one row per customer (25,000 rows)
    product_catalog.csv                            one row per product (1,175 rows)

Outputs (analytics-service/processed):
    orders.parquet, order_items.parquet, customers.parquet, products.parquet
    cleaning_report.json   every step with the number of rows or values it touched

Cleaning steps, in order (each one is recorded in the report):
    1. Remove exact duplicate rows and repeated order ids.
    2. Standardise text: trim spaces and collapse repeated spaces in every text column.
    3. Parse and validate dates: order_date must be a real date inside the expected range.
    4. Fix types: booleans as bool, counts as integers, money rounded to 2 decimals.
    5. Fill missing values that mean "none" (return status, return reason, campaign, coupon).
       Rating, review sentiment and delivery days stay blank: those orders were never delivered,
       so a filled-in value would be invented data.
    6. Check business rules (net sales and profit formulas) and flag rows that break them.
    7. Flag outliers with the IQR rule (1.5 x IQR). Outliers are kept: they are real large orders.
    8. Anonymise: drop customer_name, customer_postal_code, customer_city and the free-text
       customer_review. customer_id is already a pseudonymous code and is kept for joins.

Money columns are already in one currency scale (medians per currency are close), so the
`currency` column is kept as the customer's local currency label and amounts are treated as USD.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

MAIN_FILE = "ecommerce_sales_customer_analytics_150k.csv"
ITEMS_FILE = "order_items.csv"
CUSTOMERS_FILE = "customer_master.csv"
PRODUCTS_FILE = "product_catalog.csv"

DATE_MIN, DATE_MAX = "2015-01-01", "2030-12-31"  # anything outside is treated as a bad date
CHUNK_ROWS = 250_000  # files bigger than CHUNK_BYTES are read in chunks of this many rows
CHUNK_BYTES = 200 * 1024 * 1024

# Personal data removed before anything is stored or shown (development rule: no PII to the LLM).
PII_DROP = {
    "orders": ["customer_name", "customer_postal_code", "customer_city", "customer_review"],
    "customers": ["customer_name", "customer_postal_code", "customer_city"],
}
MONEY = ["gross_sales", "discount_amount", "tax_amount", "shipping_cost", "net_sales", "product_cost", "profit", "customer_lifetime_value"]
OUTLIER_COLUMNS = ["net_sales", "quantity", "discount_amount", "profit", "shipping_cost"]
FILL_NONE = {"return_status": "Not Returned", "return_reason": "", "campaign_name": "None", "coupon_code": "None"}
TOLERANCE = 0.02  # money rounding tolerance for the formula checks


def _read_csv(path: Path) -> pd.DataFrame:
    """Read a CSV, in chunks when the file is large, so memory stays bounded."""
    if path.stat().st_size > CHUNK_BYTES:
        return pd.concat(pd.read_csv(path, chunksize=CHUNK_ROWS, low_memory=False), ignore_index=True)
    return pd.read_csv(path, low_memory=False)


def _text_columns(df: pd.DataFrame) -> list[str]:
    return [c for c in df.columns if df[c].dtype == object]


def _standardise_text(df: pd.DataFrame) -> int:
    """Trim and collapse whitespace in place; return how many values changed."""
    changed = 0
    for c in _text_columns(df):
        s = df[c]
        cleaned = s.where(s.isna(), s.astype(str).str.strip().str.replace(r"\s+", " ", regex=True))
        cleaned = cleaned.replace("", np.nan)
        changed += int(((s != cleaned) & ~(s.isna() & cleaned.isna())).sum())
        df[c] = cleaned
    return changed


def iqr_bounds(s: pd.Series) -> tuple[float, float, float, float]:
    """(q1, q3, lower fence, upper fence) using the 1.5 x IQR rule."""
    q1, q3 = s.quantile(0.25), s.quantile(0.75)
    iqr = q3 - q1
    return float(q1), float(q3), float(q1 - 1.5 * iqr), float(q3 + 1.5 * iqr)


class Report:
    """Collects cleaning steps for cleaning_report.json and the data quality card."""

    def __init__(self) -> None:
        self.steps: list[dict] = []
        self.checks: list[dict] = []
        self.outliers: list[dict] = []
        self.tables: dict[str, dict] = {}

    def step(self, table: str, name: str, detail: str, affected: int, unit: str = "rows") -> None:
        """`affected` counts `unit`: rows, values, lines or columns."""
        self.steps.append({"table": table, "step": name, "detail": detail, "affected": int(affected), "unit": unit})


def clean_orders(raw: pd.DataFrame, rep: Report) -> pd.DataFrame:
    df = raw.copy()
    n0 = len(df)

    # 1. Duplicates
    df = df.drop_duplicates()
    dup_rows = n0 - len(df)
    before = len(df)
    df = df.drop_duplicates(subset="order_id", keep="first")
    rep.step("orders", "Remove duplicates", "Exact duplicate rows, then repeated order_id (first kept)", dup_rows + before - len(df))

    # 2. Text
    rep.step("orders", "Standardise text", "Trimmed and collapsed spaces in text columns; empty strings become blank", _standardise_text(df), "values")

    # 3. Dates
    parsed = pd.to_datetime(df["order_date"], errors="coerce", format="%Y-%m-%d")
    bad = parsed.isna() | (parsed < DATE_MIN) | (parsed > DATE_MAX)
    df = df[~bad].copy()
    df["order_date"] = parsed[~bad].dt.strftime("%Y-%m-%d")
    times = pd.to_datetime(df["order_time"], errors="coerce", format="%H:%M:%S")
    df["order_hour"] = times.dt.hour.astype("Int64")
    rep.step("orders", "Parse dates", f"order_date parsed as YYYY-MM-DD within {DATE_MIN[:4]}–{DATE_MAX[:4]}; rows with invalid dates removed; order_hour derived from order_time", int(bad.sum()))

    # 4. Types
    df["is_repeat_customer"] = df["is_repeat_customer"].astype(str).str.lower().isin(["true", "1", "yes"])
    for c in ["delivery_days", "estimated_delivery_days"]:
        df[c] = df[c].round().astype("Int64")
    for c in ["quantity", "customer_age", "loyalty_points_earned", "loyalty_points_redeemed", "customer_order_count"]:
        df[c] = pd.to_numeric(df[c], errors="coerce").astype("Int64")
    for c in MONEY + ["profit_margin_percentage"]:
        df[c] = pd.to_numeric(df[c], errors="coerce").round(2)
    rep.step("orders", "Fix types", "Booleans as true/false, counts and days as integers, money rounded to 2 decimals", 0, "values")

    # 5. Missing values that mean "none"
    filled = 0
    for c, v in FILL_NONE.items():
        m = df[c].isna()
        filled += int(m.sum())
        df.loc[m, c] = v
    df["has_coupon"] = df["coupon_code"] != "None"
    kept_blank = {c: int(df[c].isna().sum()) for c in ["customer_rating", "review_sentiment", "delivery_days"]}
    rep.step("orders", "Fill 'none' values", "return_status → 'Not Returned', return_reason → blank, campaign_name and coupon_code → 'None'. "
             f"Kept blank (not delivered, so no value exists): rating {kept_blank['customer_rating']:,}, sentiment {kept_blank['review_sentiment']:,}, delivery days {kept_blank['delivery_days']:,}", filled, "values")

    # 6. Business-rule checks (flag, never overwrite source numbers)
    net_expected = df["gross_sales"] - df["discount_amount"] + df["tax_amount"] + df["shipping_cost"]
    profit_expected = df["net_sales"] - df["product_cost"] - df["shipping_cost"]
    df["check_net_sales_ok"] = (net_expected - df["net_sales"]).abs() <= TOLERANCE
    df["check_profit_ok"] = (profit_expected - df["profit"]).abs() <= TOLERANCE
    for name, col, rule in [("Net sales formula", "check_net_sales_ok", "net_sales = gross_sales − discount_amount + tax_amount + shipping_cost"),
                            ("Profit formula", "check_profit_ok", "profit = net_sales − product_cost − shipping_cost")]:
        ok = int(df[col].sum())
        rep.checks.append({"check": name, "rule": rule, "passed": ok, "failed": len(df) - ok, "passRate": ok / len(df) * 100 if len(df) else 0.0})
    status_mismatch = int(((df["order_status"] != "Completed") & df["delivery_status"].isin(["On Time", "Early", "Delayed"])).sum())
    rep.checks.append({"check": "Delivery vs order status", "rule": "Only completed orders have a delivery outcome",
                       "passed": len(df) - status_mismatch, "failed": status_mismatch, "passRate": (len(df) - status_mismatch) / len(df) * 100 if len(df) else 0.0})

    # 7. Outliers (IQR), flagged only
    for c in OUTLIER_COLUMNS:
        s = df[c].astype(float)
        q1, q3, lo, hi = iqr_bounds(s)
        flag = (s < lo) | (s > hi)
        df[f"is_outlier_{c}"] = flag
        rep.outliers.append({"column": c, "q1": q1, "q3": q3, "lower": lo, "upper": hi, "count": int(flag.sum()), "pct": float(flag.mean() * 100)})
    rep.step("orders", "Flag outliers (IQR)", "Values outside Q1 − 1.5·IQR … Q3 + 1.5·IQR flagged in is_outlier_* columns; rows kept",
             int(df[[f"is_outlier_{c}" for c in OUTLIER_COLUMNS]].any(axis=1).sum()))

    # 8. Anonymise
    drop = [c for c in PII_DROP["orders"] if c in df.columns]
    df = df.drop(columns=drop)
    rep.step("orders", "Remove personal data", "Dropped " + ", ".join(drop) + "; customer_id kept as a pseudonymous key", len(drop), "columns")
    return df.reset_index(drop=True)


def _resolve_reused_order_ids(df: pd.DataFrame, orders: pd.DataFrame, rep: Report) -> pd.DataFrame:
    """Some order ids were generated twice in the source. The main table kept one order per id,
    but order_items.csv kept the lines of both, as separate runs of consecutive rows.
    For every id with more than one run, keep the run whose net sales add up to the order's
    net sales and drop the others, so line totals match the order again."""
    block = (df["order_id"] != df["order_id"].shift()).cumsum()
    runs = df.assign(_block=block).groupby(["order_id", "_block"], sort=False)["net_sales"].sum().reset_index()
    n_runs = runs.groupby("order_id")["_block"].transform("size")
    target = runs["order_id"].map(orders.set_index("order_id")["net_sales"])
    runs["_match"] = (runs["net_sales"] - target).abs() <= 0.05
    multi = runs[n_runs > 1]
    matched_ids = set(multi.loc[multi["_match"], "order_id"])
    drop_blocks = set(multi.loc[multi["order_id"].isin(matched_ids) & ~multi["_match"], "_block"])
    keep = ~block.isin(drop_blocks)
    unresolved = multi.loc[~multi["order_id"].isin(matched_ids), "order_id"].nunique()
    rep.step("order_items", "Resolve reused order ids",
             f"{multi['order_id'].nunique():,} order ids appear as two separate orders in order_items.csv; kept the lines that add up to the order "
             f"in the main table and removed {int((~keep).sum()):,} lines of the other order ({unresolved:,} ids could not be matched and were kept)",
             int((~keep).sum()), "lines")
    return df[keep]


def clean_items(raw_items: pd.DataFrame, products: pd.DataFrame, orders: pd.DataFrame, rep: Report) -> pd.DataFrame:
    df = raw_items.drop_duplicates().copy()
    dups = len(raw_items) - len(df)
    _standardise_text(df)
    for c in ["unit_price", "discount_amount", "gross_sales", "tax_amount", "shipping_cost", "net_sales", "product_cost", "profit"]:
        df[c] = pd.to_numeric(df[c], errors="coerce").round(2)
    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce").astype("Int64")
    orphan_orders = ~df["order_id"].isin(orders["order_id"])
    orphan_products = ~df["product_id"].isin(products["product_id"])
    df = df[~orphan_orders & ~orphan_products]
    rep.step("order_items", "Remove duplicates and orphans", f"{dups:,} duplicate lines; {int(orphan_orders.sum()):,} lines with an unknown order; "
             f"{int(orphan_products.sum()):,} with an unknown product", dups + int((orphan_orders | orphan_products).sum()), "lines")
    df = _resolve_reused_order_ids(df, orders, rep)
    df = df.merge(products[["product_id", "product_name", "product_category", "product_subcategory", "brand"]], on="product_id", how="left")
    order_cols = ["order_id", "order_date", "order_status", "sales_channel", "region", "customer_segment", "customer_country",
                  "customer_id", "customer_rating", "delivery_status"]
    df = df.merge(orders[order_cols], on="order_id", how="inner")
    rep.step("order_items", "Join product and order details", "Added product name, category, subcategory and brand from the catalogue, and date, status, "
             "channel, region and segment from the order, so product views can be filtered like orders", len(df), "lines")
    sums = df.groupby("order_id")["net_sales"].sum()
    diff = (sums - orders.set_index("order_id")["net_sales"].reindex(sums.index)).abs()
    ok = int((diff <= 0.05).sum())
    rep.checks.append({"check": "Items add up to the order", "rule": "sum of line net_sales = order net_sales",
                       "passed": ok, "failed": len(sums) - ok, "passRate": ok / len(sums) * 100 if len(sums) else 0.0})
    return df.reset_index(drop=True)


def add_primary_product(orders: pd.DataFrame, items: pd.DataFrame, rep: Report) -> pd.DataFrame:
    """The main table has no product columns. Each order gets the product of its largest line
    (by net sales) as its primary product, plus how many lines and categories it contains.
    Category totals in the dashboard use order_items, so revenue is never double counted."""
    top = items.sort_values(["order_id", "net_sales"], ascending=[True, False]).drop_duplicates("order_id")
    top = top[["order_id", "product_id", "product_category", "product_subcategory", "brand"]]
    counts = items.groupby("order_id").agg(items_count=("product_id", "size"), categories_count=("product_category", "nunique"))
    out = orders.merge(top, on="order_id", how="left").merge(counts, on="order_id", how="left")
    missing = int(out["product_id"].isna().sum())
    out["items_count"] = out["items_count"].fillna(0).astype("Int64")
    out["categories_count"] = out["categories_count"].fillna(0).astype("Int64")
    rep.step("orders", "Add primary product", "product_id, category, subcategory and brand of each order's largest line; items_count and categories_count", len(out) - missing)
    return out


def clean_customers(raw: pd.DataFrame, rep: Report) -> pd.DataFrame:
    df = raw.drop_duplicates(subset="customer_id").copy()
    _standardise_text(df)
    drop = [c for c in PII_DROP["customers"] if c in df.columns]
    df = df.drop(columns=drop)
    rep.step("customers", "Remove duplicates", "Repeated customer_id removed; text trimmed", len(raw) - len(df))
    rep.step("customers", "Remove personal data", "Dropped " + ", ".join(drop), len(drop), "columns")
    return df.reset_index(drop=True)


def clean_products(raw: pd.DataFrame, rep: Report) -> pd.DataFrame:
    df = raw.drop_duplicates(subset="product_id").copy()
    _standardise_text(df)
    rep.step("products", "Remove duplicates", "Repeated product_id removed; text trimmed", len(raw) - len(df))
    return df.reset_index(drop=True)


def _table_stats(df: pd.DataFrame) -> dict:
    cells = df.shape[0] * df.shape[1]
    return {"rows": len(df), "columns": df.shape[1], "missingCells": int(df.isna().sum().sum()),
            "missingPct": float(df.isna().sum().sum() / cells * 100) if cells else 0.0, "duplicateRows": int(df.duplicated().sum())}


def build(raw_dir: Path, out_dir: Path) -> dict:
    """Clean all four files and write Parquet plus cleaning_report.json. Returns the report."""
    t0 = time.perf_counter()
    rep = Report()
    raw_main = _read_csv(raw_dir / MAIN_FILE)
    raw_items = _read_csv(raw_dir / ITEMS_FILE)
    raw_customers = _read_csv(raw_dir / CUSTOMERS_FILE)
    raw_products = _read_csv(raw_dir / PRODUCTS_FILE)
    read_s = time.perf_counter() - t0
    raw_stats = {"orders": _table_stats(raw_main), "order_items": _table_stats(raw_items),
                 "customers": _table_stats(raw_customers), "products": _table_stats(raw_products)}

    products = clean_products(raw_products, rep)
    customers = clean_customers(raw_customers, rep)
    orders = clean_orders(raw_main, rep)
    items = clean_items(raw_items, products, orders, rep)
    orders = add_primary_product(orders, items, rep)

    out_dir.mkdir(parents=True, exist_ok=True)
    tables = {"orders": orders, "order_items": items, "customers": customers, "products": products}
    files = {}
    for name, df in tables.items():
        path = out_dir / f"{name}.parquet"
        df.to_parquet(path, index=False, compression="zstd")
        src = {"orders": MAIN_FILE, "order_items": ITEMS_FILE, "customers": CUSTOMERS_FILE, "products": PRODUCTS_FILE}[name]
        files[name] = {"csvMB": (raw_dir / src).stat().st_size / 1e6, "parquetMB": path.stat().st_size / 1e6}
        rep.tables[name] = {"raw": raw_stats[name], "clean": _table_stats(df)}

    report = {
        "builtAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "Kaggle: E-Commerce Sales and Customer Analytics (5 CSV files)",
        "dateRange": [str(orders["order_date"].min()), str(orders["order_date"].max())],
        "steps": rep.steps, "checks": rep.checks, "outliers": rep.outliers, "tables": rep.tables, "files": files,
        "piiRemoved": sorted(set(PII_DROP["orders"]) | set(PII_DROP["customers"])),
        "seconds": {"readCsv": round(read_s, 2), "total": round(time.perf_counter() - t0, 2)},
    }
    (out_dir / "cleaning_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    from config import Config

    rep = build(Path(Config.RAW_DIR), Path(Config.PROCESSED_DIR))
    print(f"Built {Config.PROCESSED_DIR} in {rep['seconds']['total']}s")
    for name, t in rep["tables"].items():
        f = rep["files"][name]
        print(f"  {name:12} {t['raw']['rows']:>8,} → {t['clean']['rows']:>8,} rows, {t['clean']['columns']} cols   CSV {f['csvMB']:.1f} MB → Parquet {f['parquetMB']:.1f} MB")
    for s in rep["steps"]:
        print(f"  [{s['table']}] {s['step']}: {s['affected']:,}")
    for c in rep["checks"]:
        print(f"  check {c['check']}: {c['passRate']:.2f}% pass ({c['failed']:,} fail)")


if __name__ == "__main__":
    main()
