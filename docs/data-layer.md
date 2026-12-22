# Data layer (Task A)

How ECommerceLens turns the five raw CSV files into a clean, anonymised dataset that the
dashboard and the AI assistant query. Numbers below were measured on the real data.

## Pipeline

```
data/raw/*.csv ──► python -m data.cleaner ──► analytics-service/processed/*.parquet + cleaning_report.json
                                                     │
                          Flask (analytics-service) loads once per process (data/loader.py)
                                                     │
             /analytics/* pages · /data/query/* · /data/schema · /data/quality · AI pipeline
```

| Table | Raw rows | Clean rows | Columns | Grain |
|---|---|---|---|---|
| orders | 138,116 | 138,116 | 57 | one order |
| order_items | 397,569 | 365,978 | 25 | one product line |
| customers | 25,000 | 25,000 | 8 | one customer |
| products | 1,175 | 1,175 | 9 | one product |

The cleaned totals match the publisher's `dataset_statistics.csv` exactly: net sales
$177,134,263.74, profit $76,146,395.76, AOV $1,282.50, return rate 6.85 %, cancellation
rate 6.08 %, average rating 3.68, 24,911 customers with orders (`tests/test_real_data.py`).

## Cleaning steps (`analytics-service/data/cleaner.py`)

1. **Duplicates** – exact duplicate rows and repeated `order_id` removed (none found in orders).
2. **Text standardisation** – trim and collapse spaces; empty strings become blank.
3. **Dates** – `order_date` parsed and range-checked; `order_hour` derived from `order_time`.
4. **Types** – booleans, integer counts, money rounded to 2 decimals.
5. **Missing values that mean "none"** – `return_status` → "Not Returned", `return_reason` → blank,
   `campaign_name` / `coupon_code` → "None" (451,043 values). Rating, sentiment and delivery days stay
   blank for the 24,557 undelivered orders: filling them would invent data.
6. **Business-rule checks** – `net_sales = gross − discount + tax + shipping` and
   `profit = net_sales − product_cost − shipping_cost` hold for 100 % of orders.
7. **Outliers (IQR, 1.5 × IQR)** – flagged in `is_outlier_*` columns, not removed: they are real
   large orders (e.g. 4.66 % of orders have net sales above $3,689).
8. **Anonymisation** – `customer_name`, `customer_postal_code`, `customer_city` and the free-text
   `customer_review` are dropped. `customer_id` is a pseudonymous code and stays for joins.

### Finding: reused order ids in `order_items.csv`
11,226 order ids appear in `order_items.csv` as **two different orders** (two separate runs of
rows). The main table kept one order per id, so before cleaning the line totals of those orders were
too high and item revenue summed to $192.4M instead of $177.1M. The cleaner keeps the run of lines
whose net sales equal the order's net sales and removes the other 31,591 lines. After this, line
totals match their orders for 100 % of orders.

### Modelling decisions
- **Amounts are on one USD scale.** Median order values are similar in every currency (USD 916,
  INR 991, GBP 1,036), so `currency` is a label, not a unit to convert.
- **Net sales are kept for every order status**, as in the source and the publisher's totals.
  Cancelled and returned orders can be excluded with a filter on `order_status`.
- **Products.** The main table has no product columns. Each order gets a *primary product* (its
  largest line) for order-level filtering; category, product and brand totals use `order_items`,
  so an order with three categories counts once in each and revenue is never double counted.

## Storage choice: Parquet + pandas

| Storage | File size (orders) | Load time (median) |
|---|---|---|
| CSV | 48.7 MB | 898 ms |
| Parquet (zstd) | 8.5 MB | 165 ms |

All four Parquet files together are 22.5 MB, against 88.6 MB of CSV.

| Option | Why / why not |
|---|---|
| **pandas + Parquet (chosen)** | 138k orders and 366k lines fit easily in memory (about 250 MB). Parquet keeps types, is 5.7× smaller than CSV and loads 5× faster. Every query below runs in under 100 ms. One library for loading, cleaning, querying and the LLM-generated code. |
| CSV only | Simple, but re-parses dates and numbers on every start and is 5–6× larger. |
| DuckDB | SQL over Parquet and faster on tens of millions of rows. Not needed at this size, and the LLM would then have to write SQL as well as pandas. A drop-in option if the data grows. |
| MongoDB | Kept for application data (users, chats, logs). Analytical group-bys over 138k rows are simpler and faster in pandas than in an aggregation pipeline. |

The cleaner reads any CSV larger than 200 MB in chunks of 250,000 rows (`CHUNK_BYTES`,
`CHUNK_ROWS`), so a file above one million rows does not need to fit in memory twice.

## Query modes (`analytics-service/data/query_engine.py`)

Both accept only known tables, columns, operators (`= != > >= < <= in, not in, between, contains`)
and aggregations (`count sum mean min max median nunique`), return a DataFrame and log their time.

- **Group-by** – `POST /data/query/groupby`: up to 3 group columns, several aggregations per column.
- **Filter** – `POST /data/query/filter`: rows matching all conditions, chosen columns, sorted, limited.

| Query | Rows scanned | Rows matched | Median time |
|---|---|---|---|
| Group-by: net sales sum/mean/max by region | 138,116 | 138,116 | 49 ms |
| Group-by: 2 columns, 4 metrics (category × channel, lines) | 365,978 | 365,978 | 86 ms |
| Filtered aggregation: 2025, South, Website+App → by day | 138,116 | 6,567 | 56 ms |
| Filtered aggregation: lines, Electronics, rating ≥ 4 → by brand | 365,978 | 5,936 | 96 ms |
| Filter rows: orders over $10,000 in 2025, top 50 | 138,116 | 5 | 11 ms |

Target: filtered aggregation under 500 ms. Re-run with `python scripts/benchmark_data.py`
(results in `docs/benchmarks/data-layer.json`; times vary by machine).

## Schema inspection and profiling

- `GET /data/schema?table=orders` – every column's dtype, kind, unique count, null count and %,
  sample values, allowed values for categories, min/max/mean for numbers, and a description with
  synonyms. Personal-data columns never show samples. This JSON is what the LLM prompt uses.
- `GET /data/profile` – per-column missing %, distinct values, statistics and IQR outliers.
- `GET /data/quality` – the data quality card: completeness per table, duplicates, missing values
  with reasons, IQR outliers for key measures, rule checks, cleaning steps and storage.

## Rebuild

```powershell
cd analytics-service
.\.venv\Scripts\Activate.ps1
python -m data.cleaner              # about 15 seconds
python scripts\benchmark_data.py    # optional
python -m pytest                    # 50 tests; the real-data tests need analytics-service/processed
```
