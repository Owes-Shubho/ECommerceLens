"""Benchmark the live AI assistant on 10 questions (Task B, milestone M3).

Run from the analytics-service folder (needs OPENROUTER_API_KEY and data/processed):

    python scripts/benchmark_llm.py            # all 10 questions
    python scripts/benchmark_llm.py 1 4 7      # only some of them

For every question the expected answer is computed directly with pandas, then compared with what
the pipeline returned:
  accuracy      the expected figure (and label, for rankings) is in the result, within 0.5 %
  completeness  the result has every expected part (e.g. both sides of a comparison, all 12 months)
  format        the answer is non-empty Markdown with a bold key figure and a valid chart choice
Each question uses 2–3 free-model requests (the free tier allows 50 a day without credit).
Writes ../docs/benchmarks/llm-benchmark.json and .md (questions, code, answers, scores, models,
tokens and latency).
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("DATA_SOURCE", "parquet")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from ai.orchestrator import ask  # noqa: E402
from config import Config  # noqa: E402
from data.loader import get_dataset  # noqa: E402

ds = get_dataset()
O, I = ds.orders, ds.items
Y = O["order_date"].str[:4]
IY = I["order_date"].str[:4]


def margin(df):
    return df["profit"].sum() / df["net_sales"].sum() * 100


# (question, expected) - expected: {"values": [numbers that must appear], "labels": [text that must appear first/anywhere], "rows": n}
def cases():
    by_ch = O[Y == "2024"].groupby("sales_channel")["net_sales"].sum().sort_values(ascending=False)
    ret = (O.assign(r=O["order_status"] == "Returned").groupby("region")["r"].mean() * 100).sort_values(ascending=False)
    brands = I[I["product_category"] == "Electronics"].groupby("brand")["profit"].sum().sort_values(ascending=False).head(5)
    m25 = O[Y == "2025"].groupby(O["order_date"].str[:7]).size()
    web, app = O[(Y == "2025") & (O["sales_channel"] == "Website")], O[(Y == "2025") & (O["sales_channel"] == "Mobile App")]
    pay = O.groupby("payment_method")["discount_amount"].mean().sort_values(ascending=False)
    cat_units = I[IY == "2025"].groupby("product_category")["quantity"].sum().sort_values()
    return [
        ("What was the total revenue in 2025?", {"values": [O.loc[Y == "2025", "net_sales"].sum()]}),
        ("Which sales channel brought in the most turnover last year?", {"labels": [by_ch.index[0]], "values": [by_ch.iloc[0]]}),
        ("Show me the number of orders per month in 2025", {"values": [m25.iloc[0], m25.iloc[-1]], "rows": 12}),
        ("What's the average order value for VIP customers?", {"values": [O.loc[O["customer_segment"] == "VIP", "net_sales"].mean()]}),
        ("Which region has the highest return rate?", {"labels": [ret.index[0]], "values": [ret.iloc[0]]}),
        ("Top 5 brands by profit in the Electronics department", {"labels": list(brands.index), "values": [brands.iloc[0]], "rows": 5}),
        ("How many orders were cancelled in 2023?", {"values": [int(((Y == "2023") & (O["order_status"] == "Cancelled")).sum())]}),
        ("Compare the profit margin of Website and Mobile App orders in 2025", {"labels": ["Website", "Mobile App"], "values": [margin(web), margin(app)]}),
        ("Which payment method has the biggest average discount per order?", {"labels": [pay.index[0]], "values": [pay.iloc[0]]}),
        ("Which product category sold the fewest units in 2025, and how many?", {"labels": [cat_units.index[0]], "values": [cat_units.iloc[0]]}),
    ]


def numbers_in(result: dict) -> list[float]:
    if not result:
        return []
    if result["kind"] == "value":
        v = result["value"]
        return [float(v)] if isinstance(v, (int, float)) and not isinstance(v, bool) else []
    return [float(v) for r in result["rows"] for v in r.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]


def texts_in(result: dict) -> list[str]:
    if not result or result["kind"] == "value":
        return [str(result.get("value"))] if result else []
    return [str(v) for r in result["rows"] for v in r.values() if isinstance(v, str)]


def close(a: float, b: float) -> bool:
    return abs(a - b) <= max(0.005 * abs(b), 0.011)


def score(d: dict, exp: dict) -> dict:
    res = d.get("result")
    nums, texts = numbers_in(res), texts_in(res)
    found_vals = [any(close(n, v) for n in nums) for v in exp.get("values", [])]
    found_labels = [lab in texts for lab in exp.get("labels", [])]
    first_label_ok = True
    if exp.get("labels") and res and res["kind"] == "table" and res["rows"] and len(exp["labels"]) == 1:
        first_label_ok = exp["labels"][0] in [str(v) for v in res["rows"][0].values()]
    accurate = d["status"] == "answered" and bool(found_vals) and found_vals[0] and (not found_labels or found_labels[0]) and first_label_ok
    complete = d["status"] == "answered" and all(found_vals) and all(found_labels) and (not exp.get("rows") or (res and res["totalRows"] >= exp["rows"]))
    ans = d.get("answer") or ""
    fmt = d["status"] == "answered" and len(ans) > 20 and "**" in ans and d.get("chart", {}).get("type") in {"bar", "line", "scatter", "table", "none"}
    return {"accuracy": bool(accurate), "completeness": bool(complete), "format": bool(fmt)}


def main() -> None:
    all_cases = cases()
    pick = [int(a) for a in sys.argv[1:]] or list(range(1, len(all_cases) + 1))
    rows = []
    for n in pick:
        q, exp = all_cases[n - 1]
        print(f"[{n}/{len(all_cases)}] {q}", flush=True)
        d = ask(q, f"bench-{n}-{int(time.time())}")
        s = score(d, exp)
        rows.append({"n": n, "question": q, "status": d["status"], **s, "retried": d.get("retried", False), "models": d["llm"]["models"],
                     "tokens": d["llm"]["totalTokens"], "llmLatencyMs": d["llm"]["llmLatencyMs"], "elapsedMs": d["elapsedMs"],
                     "plan": d.get("plan"), "code": d.get("code"), "answer": d.get("answer"), "expected": {k: [str(x) for x in v] if isinstance(v, list) else v for k, v in exp.items()},
                     "error": d.get("error")})
        print(f"     {d['status']} · accuracy {s['accuracy']} · complete {s['completeness']} · format {s['format']} · {d['elapsedMs'] / 1000:.1f}s · {', '.join(d['llm']['models'])}", flush=True)

    n = len(rows) or 1
    summary = {"ranAt": datetime.now(timezone.utc).isoformat(timespec="seconds"), "mainModel": Config.LLM_MODEL, "fallbacks": Config.LLM_FALLBACK_MODELS,
               "questions": len(rows), "accuracyPct": round(sum(r["accuracy"] for r in rows) / n * 100, 1),
               "completenessPct": round(sum(r["completeness"] for r in rows) / n * 100, 1), "formatPct": round(sum(r["format"] for r in rows) / n * 100, 1),
               "retries": sum(r["retried"] for r in rows), "medianSeconds": round(pd.Series([r["elapsedMs"] for r in rows]).median() / 1000, 1) if rows else 0,
               "avgTokens": round(sum(r["tokens"] for r in rows) / n)}
    out = Path(__file__).resolve().parents[2] / "docs" / "benchmarks"
    out.mkdir(parents=True, exist_ok=True)
    (out / "llm-benchmark.json").write_text(json.dumps({"summary": summary, "results": rows}, indent=2, default=str), encoding="utf-8")
    yes = lambda b: "✅" if b else "❌"  # noqa: E731
    md = [f"# LLM benchmark · {summary['ranAt']}", "",
          f"Main model `{summary['mainModel']}`, fallbacks {', '.join(f'`{m}`' for m in summary['fallbacks'])}.", "",
          f"**Accuracy {summary['accuracyPct']}% · completeness {summary['completenessPct']}% · format {summary['formatPct']}%** · "
          f"{summary['retries']} auto-repairs · median {summary['medianSeconds']} s · about {summary['avgTokens']:,} tokens per question", "",
          "| # | Question | Accuracy | Complete | Format | Model(s) | Tokens | Time |", "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['n']} | {r['question']} | {yes(r['accuracy'])} | {yes(r['completeness'])} | {yes(r['format'])} | {', '.join(m.split('/')[-1] for m in r['models'])} | {r['tokens']:,} | {r['elapsedMs'] / 1000:.1f}s |")
    md.append("")
    for r in rows:
        md += [f"## {r['n']}. {r['question']}", "", f"Status: {r['status']}" + (f" ({r['error']['message']})" if r.get("error") else ""), "",
               "```python", r["code"] or "", "```", "", r["answer"] or "", ""]
    (out / "llm-benchmark.md").write_text("\n".join(md), encoding="utf-8")
    print(f"\nAccuracy {summary['accuracyPct']}% · completeness {summary['completenessPct']}% · format {summary['formatPct']}% · median {summary['medianSeconds']}s")
    print(f"Saved {out / 'llm-benchmark.md'}")


if __name__ == "__main__":
    main()
