# ECommerceLens — analytics service (Python / Flask)

Analytics, forecasting, anomaly detection, the AI query pipeline and data profiling. **No database for analytics:** `data/cleaner.py` turns the raw CSVs in `../data/raw` into cleaned, anonymised Parquet files in `../data/processed`, and `data/loader.py` loads them once per process (138,116 orders, 365,978 order lines). Without them it falls back to the demo sample. Details and benchmarks: [`docs/data-layer.md`](../docs/data-layer.md).

## Run it

```bash
cd analytics-service
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
python -m data.cleaner        # build data/processed from data/raw (about 15 s, once)
python app.py                 # http://localhost:5001
python scripts/check_llm.py   # test the OpenRouter key
python scripts/benchmark_data.py  # query timings for the report
pytest                        # 50 tests (13 need data/processed)
```

Production-style: `waitress-serve --port=5001 app:app` (Windows) or `gunicorn -w 2 -b 0.0.0.0:5001 app:app`.
Settings are in `.env` (copy `.env.example`). `DATA_SOURCE=auto` uses the real data when it has been built, `parquet` requires it, `demo` forces the sample.

## Endpoints

Every success response is `{ "data": …, "meta": { "executionMs", "requestId", "dataSource" } }` with an `X-Execution-Time-Ms` header. Every error is `{ "error": { "code", "message", "details?" } }`.

| Method | Path | Query / body |
|---|---|---|
| GET | `/health`, `/meta`, `/schema` | |
| GET | `/analytics/overview`, `/customers`, `/operations` | `range` (30D, 90D, YTD, 1Y, All), `region`, `channel`, `category`, `segment` |
| GET | `/analytics/sales` | filters + `granularity` (Day, Week, Month) |
| GET | `/analytics/products` | filters + `focusCategory` |
| GET | `/analytics/compare` | filters + `dimension`, `a`, `b` |
| GET | `/ml/forecast` | `granularity` (Daily, Weekly), `model` (baseline, lstm, gru), `horizon`, `category`, `channel` |
| GET | `/ml/anomalies` | `metric` (orders, net), `threshold`, `category`, `channel` |
| POST | `/ai/ask` | `{ "question": "...", "conversationId": "..." }` |
| DELETE | `/ai/conversations/<id>` | |
| GET | `/ai/guardrail-events` | |
| GET | `/data/sources`, `/data/quality` (quality card), `/data/profile` (per-column profile with IQR outliers) | |
| GET | `/data/schema` | `table` (orders, order_items, customers, products): types, unique and null counts, samples |
| POST | `/data/query/groupby` | `{ "table", "group_by": [...], "metrics": { "col": ["sum", "mean"] }, "filters": [...], "sort_by", "limit" }` |
| POST | `/data/query/filter` | `{ "table", "filters": [{ "column", "op", "value" }], "columns", "sort_by", "limit" }` |
| GET / POST | `/ai/llm/status`, `/ai/llm/ping` | OpenRouter configuration and a live test call |
| POST | `/data/profile` | multipart `file` (CSV) |

Response shapes match the frontend's types in `frontend/src/services/analytics.ts`.

## How it is organised

- `data/` — `cleaner.py` (8 cleaning steps + anonymisation → Parquet), `loader.py` (real data or demo), `demo.py` (generator), `filters.py`, `query_engine.py` (group-by and filter query modes plus JSON query plans; whitelisted columns and operators only, timed), `schema.py` (schema inspection for the LLM), `profiler.py` (profiling, IQR outliers, quality report)
- `analytics/` — one module per page, plus `storytelling.py` (computed insights)
- `ml/` — `baseline.py` (real linear regression), `lstm.py` / `gru.py` (stand-ins with the final interface until the PyTorch models from Phase 20), `evaluation.py` (MAE, RMSE, MAPE, R²), `inference.py` (chronological 70/15/15 split), `anomaly.py`
- `guardrails/` — input, privacy, schema, query, execution and output guards, plus `audit.py`
- `ai/` — `orchestrator.py` (guardrails → plan → validated execution → answer from the result), `model_router.py`, `token_manager.py`, `schema_retriever.py`, `context_manager.py`, `prompt_builder.py`, `openrouter_client.py` (used once `OPENROUTER_API_KEY` is set in Phase 11)

Not built yet: `data/parquet.py`, `versioning.py` (Phase 25) and `reporting/` (Phase 26).
