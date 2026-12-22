# AI assistant: LLM integration (Task B)

The assistant answers questions about the real dataset with live calls to an open model through
OpenRouter. Nothing is simulated: every answer comes from code the model wrote, run on the data.

## Models

| Role | Model | Why |
|---|---|---|
| Main | `google/gemma-4-31b-it:free` | Open 31B model, 262K context, JSON mode, free |
| Fallback 1 | `google/gemma-4-26b-a4b-it:free` | Smaller Gemma 4, same family and prompt behaviour |
| Fallback 2 | `z-ai/glm-5.3:free` | Different provider, so one provider's outage does not stop the chat |
| Fallback 3 | `openrouter/free` | OpenRouter picks any free model; last resort (can be a very small model) |

A model is skipped when it is rate limited (the main model gets one retry 2 s later), times out, errors, returns
nothing, is unavailable (HTTP 404) or is cut off at the token limit (`ai/openrouter_client.py`).
Only free models are used: the project spends nothing on inference. The trade-off is reliability:
on 22 Dec 2026 at midday Gemma 4 31B, Gemma 4 26B and GLM 5.3 were all "rate-limited upstream",
and Nvidia had withdrawn the free Nemotron Ultra endpoint (HTTP 404). The paid version of Gemma 4 31B
($0.20 / $0.40 per million tokens, about $0.002 per question) is the option if the demo needs a
guaranteed answer. Settings live in
`analytics-service/.env` (`LLM_MODEL`, `LLM_FALLBACK_MODELS`, `LLM_MAX_TOKENS`, `LLM_TIMEOUT_S`).
During development Gemma's only free provider (Google AI Studio) often answered HTTP 429
"Provider returned error", so most test answers came from a fallback model. The model used is shown under
every answer and stored in the benchmark files.

### Self-hosted models (LM Studio, Ollama, llama.cpp)
Any OpenAI-compatible server can be used by naming its model with a `local/` prefix, for example
`LLM_MODEL=local/google/gemma-4-e4b` with `LOCAL_LLM_BASE_URL=http://localhost:1234/v1` (LM Studio's
default). Local and OpenRouter models can be mixed in one chain, e.g. local first with OpenRouter as
fallback. Differences handled in the client: no OpenRouter JSON mode (LM Studio rejects
`json_object`; the prompt asks for JSON and the reply is parsed), no OpenRouter reasoning option, a
longer timeout (`LOCAL_LLM_TIMEOUT_S`), and "server not reachable" moves on to the next model. A local
model only works while the app runs on the same machine (or network) as the model server, so the
deployed demo needs an OpenRouter model.

## Pipeline (`analytics-service/ai/orchestrator.py`)

```
question → guardrails (input, privacy) → Phase 1: LLM writes pandas code
         → Phase 2: sandbox runs it on the real data ── error? → LLM fixes it once → run again
         → Phase 3: LLM writes the Markdown answer, chooses a chart and writes a caption from the result
```

### B1 · Schema-aware prompt (`ai/prompts.py`)
The system prompt is generated from the loaded data (`data/schema.inspect_schema`): every column of
the four tables with its type, description, allowed values (for columns with up to 20 values),
ranges, sample values and % blank. It adds a synonym map (revenue/sales/turnover → `net_sales`,
department → `product_category`, app/web → `sales_channel`, …), business rules (margin = profit ÷
net sales, AOV, return rate, which table to use for category totals, what "this year" means) and
three worked examples. No rows of data are sent, only the schema: about 3,500 prompt tokens.

### B2 · Text-to-code with a sandbox (`ai/sandbox.py`)
| Rule | Why |
|---|---|
| No `import` / `from … import` | No access to os, sys, subprocess, sockets or HTTP libraries |
| No names or attributes starting with `_` | Blocks `__import__`, `__builtins__`, `__class__.__subclasses__()` escapes |
| Blocked functions: `open`, `eval`, `exec`, `compile`, `getattr`, `globals`, `input`, … | No file access, no running strings as code, no reaching hidden objects |
| Blocked methods: `read_*`, `to_csv`, `to_parquet`, `to_sql`, `to_pickle`, … | pandas can read and write files and URLs; the code may only compute |
| No `def`, `class`, `with`, `while`, `global` | Keeps the code a short analysis; no endless loops |
| No `inplace=True`; tables passed as copy-on-write views | The code can never change the loaded data |
| Own minimal built-ins (`len`, `sum`, `round`, …) | Even a missed name cannot reach Python's import machinery |
| 10 s time limit, at most 200 result rows | Slow or huge results cannot block the service |

The code is checked with Python's `ast` module before it runs. If it fails (syntax, wrong column,
rejected), the error goes back to the model once with a request to fix it ("Code auto-repaired" in
the UI). A second failure returns a clear error and the last code.

### B3 · Preset insight reports (`ai/insights.py`)
*Dataset overview*, *Trends and comparison* and *Anomaly report*: the figures are computed with
pandas (exact), then the model writes a short report (headline, key findings, what to look at next)
from those facts only. Reports are cached until refreshed to save free-tier requests.

### B4 · Conversation memory (`ai/memory.py`)
The last 5 turns per conversation (question, plan, code, short answer) are sent with each new
question, so follow-ups like "what about profit?" or "only for 2024" work. *New conversation*
clears it on the server (`DELETE /ai/conversations/<id>`).

### B5 · Validation and feedback
Empty answers, truncated answers (`finish_reason = length`), timeouts, rate limits, invalid JSON and a
bad key each return a specific, readable message. The UI shows an elapsed-time counter while the
pipeline runs, and under each answer: models, tokens, LLM time, query time and memory use.

## Findings while testing on the real data
- **Rounding before ranking.** For "Which region has the highest return rate?" the model rounded to
  2 decimals before sorting; North (7.1102 %) and Central (7.1084 %) became a tie and Central was
  reported. The prompt now says to rank on unrounded values and round last, with an example. The
  benchmark caught this because it compares against exact pandas results.
- **Reasoning models and token limits.** A reasoning model spent its 1,200-token budget thinking and
  the answer was cut off. The limit is now 4,096 and a cut-off answer moves on to the next model.

## Benchmark (`analytics-service/scripts/benchmark_llm.py`)
Ten differently worded questions (synonyms such as "turnover", "department", "VIP"; time phrases
such as "last year"; rankings, comparisons, trends and counts). For each, the expected figure is
computed directly with pandas and compared with the pipeline's result:

- **accuracy**: the expected value (and label for rankings) is in the result, within 0.5 %
- **completeness**: every expected part is present (both sides of a comparison, all 12 months, 5 brands)
- **format**: Markdown answer with a bold key figure and a valid chart choice

Run `python scripts/benchmark_llm.py` (uses about 25–30 free requests) and the results are written to
`docs/benchmarks/llm-benchmark.md` and `.json` with the code, answers, models, tokens and time per question.
