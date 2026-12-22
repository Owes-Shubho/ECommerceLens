"""Benchmark the data layer and write the numbers the report needs.

Run from the analytics-service folder after `python -m data.cleaner`:

    python scripts/benchmark_data.py

Measures (median of several runs):
  - loading the main table from CSV vs from Parquet, and file sizes
  - the two query modes on the full data: group-by and filtered aggregation, target < 500 ms
Writes ../docs/benchmarks/data-layer.json and prints a Markdown table.
"""
from __future__ import annotations

import json
import os
import statistics
import sys
import time
from pathlib import Path

os.environ.setdefault("DATA_SOURCE", "parquet")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from config import Config  # noqa: E402
from data.cleaner import MAIN_FILE  # noqa: E402
from data.loader import get_dataset  # noqa: E402
from data.query_engine import Condition, FilterQuery, GroupByQuery, run_filter, run_groupby  # noqa: E402

RUNS = 7


def median_ms(fn, runs: int = RUNS) -> float:
    fn()  # warm-up
    times = []
    for _ in range(runs):
        t0 = time.perf_counter()
        fn()
        times.append((time.perf_counter() - t0) * 1000)
    return round(statistics.median(times), 1)


def main() -> None:
    raw, processed = Path(Config.RAW_DIR), Path(Config.PROCESSED_DIR)
    results: dict = {"rows": None, "storage": {}, "queries": []}

    csv_ms = median_ms(lambda: pd.read_csv(raw / MAIN_FILE, low_memory=False), runs=3)
    pq_ms = median_ms(lambda: pd.read_parquet(processed / "orders.parquet"), runs=3)
    results["storage"] = {
        "csv": {"file": MAIN_FILE, "mb": round((raw / MAIN_FILE).stat().st_size / 1e6, 1), "loadMs": csv_ms},
        "parquet": {"file": "orders.parquet", "mb": round((processed / "orders.parquet").stat().st_size / 1e6, 1), "loadMs": pq_ms},
    }

    ds = get_dataset()
    results["rows"] = {"orders": len(ds.orders), "order_items": len(ds.items)}
    year = Condition(column="order_date", op="between", value=["2025-01-01", "2025-12-31"])
    cases = [
        ("Group-by: net sales sum/mean/max by region", GroupByQuery(group_by=["region"], metrics={"net_sales": ["sum", "mean", "max"]})),
        ("Group-by: 2 columns, 4 metrics (category × channel, lines)",
         GroupByQuery(table="order_items", group_by=["product_category", "sales_channel"], metrics={"net_sales": ["sum", "mean"], "profit": ["sum"], "quantity": ["sum"]})),
        ("Filtered aggregation: 2025, South, Website+App → by day",
         GroupByQuery(group_by=["order_date"], metrics={"net_sales": ["sum"], "order_id": ["count"]},
                      filters=[year, Condition(column="region", op="=", value="South"), Condition(column="sales_channel", op="in", value=["Website", "Mobile App"])])),
        ("Filtered aggregation: lines, Electronics, rating ≥ 4 → by brand",
         GroupByQuery(table="order_items", group_by=["brand"], metrics={"net_sales": ["sum"], "profit": ["sum", "mean"]},
                      filters=[Condition(column="product_category", op="=", value="Electronics"), Condition(column="customer_rating", op=">=", value=4)])),
        ("Filter rows: orders over $10,000 in 2025, top 50",
         FilterQuery(filters=[year, Condition(column="net_sales", op=">", value=10000)], columns=["order_id", "order_date", "region", "net_sales"], sort_by="net_sales")),
    ]
    for name, q in cases:
        run = (lambda q=q: run_groupby(q)) if isinstance(q, GroupByQuery) else (lambda q=q: run_filter(q))
        ms = median_ms(run)
        _, info = run()
        results["queries"].append({"query": name, "medianMs": ms, "rowsScanned": info["rowsScanned"], "rowsMatched": info["rowsMatched"], "under500ms": ms < 500})

    out = Path(__file__).resolve().parents[2] / "docs" / "benchmarks" / "data-layer.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")

    s = results["storage"]
    print(f"\nRows: {results['rows']['orders']:,} orders, {results['rows']['order_items']:,} order lines\n")
    print("| Storage | File size | Load time (median) |\n|---|---|---|")
    print(f"| CSV | {s['csv']['mb']} MB | {s['csv']['loadMs']:,.0f} ms |")
    print(f"| Parquet (zstd) | {s['parquet']['mb']} MB | {s['parquet']['loadMs']:,.0f} ms |")
    print("\n| Query | Rows scanned | Rows matched | Median time | < 500 ms |\n|---|---|---|---|---|")
    for r in results["queries"]:
        print(f"| {r['query']} | {r['rowsScanned']:,} | {r['rowsMatched']:,} | {r['medianMs']} ms | {'yes' if r['under500ms'] else 'NO'} |")
    print(f"\nSaved {out}")


if __name__ == "__main__":
    main()
