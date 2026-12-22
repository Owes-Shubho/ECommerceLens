"""Preset insight reports (Task B3): dataset overview, trend and comparison, anomaly report.

Each report computes its facts with pandas (exact, no LLM code), then asks the LLM to write a short
narrative from those facts only. Reports are cached until `refresh=True`, which saves free-tier calls.
"""
from __future__ import annotations

import threading
import time

import pandas as pd

from analytics.common import group, kpis, scoped, scoped_items
from data.filters import ALL, Filters
from data.loader import get_dataset

from . import openrouter_client as llm, prompts
from .orchestrator import PipelineError, _call, _summary

KINDS = {
    "overview": "Dataset overview",
    "trend": "Trends and comparison",
    "anomaly": "Anomaly report",
}
_cache: dict[tuple[str, int], dict] = {}
_lock = threading.Lock()


def _r(v: float, d: int = 2) -> float:
    return round(float(v), d)


def _k(d: dict) -> dict:
    return {"netSales": _r(d["netSales"]), "profit": _r(d["profit"]), "orders": d["orders"], "aov": _r(d["aov"]), "marginPct": _r(d["marginPct"]),
            "returnRatePct": _r(d["returnRate"]), "cancellationRatePct": _r(d["cancellationRate"]), "avgRating": _r(d["avgRating"]),
            "customers": d["customers"], "onTimeRatePct": _r(d["onTimeRate"])}


def _shares(df: pd.DataFrame, total: float, n: int = 5) -> list[dict]:
    return [{"name": r.key, "netSales": _r(r.netSales), "sharePct": _r(r.netSales / total * 100 if total else 0), "marginPct": _r(r.profit / r.netSales * 100 if r.netSales else 0)}
            for r in df.head(n).itertuples()]


def overview_facts() -> tuple[dict, dict]:
    ds = get_dataset()
    f = Filters(range="1Y")
    _, cur, prev, period = scoped(f)
    items = scoped_items(f)
    lines = items if items is not None else cur
    k, p = kpis(cur), kpis(prev)
    total = k["netSales"]
    cats = group(lines, "product_category")
    facts = {
        "dataset": {"orders": len(ds.orders), "from": ds.min_date, "to": ds.max_date, "allTime": _k(kpis(ds.orders))},
        "period": f"{period.from_} to {period.to}", "comparedWith": f"{period.prev[0]} to {period.prev[1]}",
        "last12Months": _k(k), "previous12Months": _k(p),
        "changePct": {m: _r((k[m] - p[m]) / p[m] * 100) for m in ("netSales", "profit", "orders", "aov") if p[m]},
        "topCategories": _shares(cats, total),
        "channels": _shares(group(cur, "sales_channel"), total),
        "regions": _shares(group(cur, "region"), total),
    }
    chart = {"type": "bar", "x": "category", "y": "net_sales",
             "rows": [{"category": c["name"], "net_sales": c["netSales"]} for c in _shares(cats, total, 15)]}
    return facts, chart


def trend_facts() -> tuple[dict, dict]:
    ds = get_dataset()
    o = ds.orders
    lines = ds.items if ds.items is not None else o
    year = o["order_date"].str[:4]
    yearly = o.groupby(year).agg(net_sales=("net_sales", "sum"), orders=("order_id", "size"), profit=("profit", "sum"))
    yearly["growthPct"] = (yearly["net_sales"].pct_change() * 100).round(2)
    month = o["order_date"].str[:7]
    monthly = o.groupby(month).agg(net_sales=("net_sales", "sum"), orders=("order_id", "size")).tail(24)
    last, prev = ds.max_date[:4], str(int(ds.max_date[:4]) - 1)
    ly = lines["order_date"].str[:4]
    cat = pd.DataFrame({"cur": lines[ly == last].groupby("product_category")["net_sales"].sum(),
                        "prev": lines[ly == prev].groupby("product_category")["net_sales"].sum()}).fillna(0)
    cat["changePct"] = ((cat["cur"] - cat["prev"]) / cat["prev"].where(cat["prev"] != 0) * 100).round(2)
    cat = cat.sort_values("changePct", ascending=False)
    ch = pd.DataFrame({"cur": o[year == last].groupby("sales_channel")["net_sales"].sum(),
                       "prev": o[year == prev].groupby("sales_channel")["net_sales"].sum()})
    ch["changePct"] = ((ch["cur"] - ch["prev"]) / ch["prev"] * 100).round(2)
    best_month = monthly["net_sales"].idxmax()
    worst_month = monthly["net_sales"].idxmin()
    facts = {
        "yearly": [{"year": y, "netSales": _r(r.net_sales), "orders": int(r.orders), "profit": _r(r.profit), "growthPct": None if pd.isna(r.growthPct) else _r(r.growthPct)}
                   for y, r in yearly.iterrows()],
        "last24Months": {"best": {"month": best_month, "netSales": _r(monthly.loc[best_month, "net_sales"])},
                         "worst": {"month": worst_month, "netSales": _r(monthly.loc[worst_month, "net_sales"])},
                         "averageMonthlyNetSales": _r(monthly["net_sales"].mean())},
        f"categoryChange{last}vs{prev}": {"fastestGrowing": [{"category": c, "changePct": _r(r.changePct)} for c, r in cat.head(3).iterrows()],
                                          "biggestDecline": [{"category": c, "changePct": _r(r.changePct)} for c, r in cat.tail(3).iloc[::-1].iterrows()]},
        f"channelChange{last}vs{prev}": [{"channel": c, "netSales": _r(r.cur), "changePct": _r(r.changePct)} for c, r in ch.sort_values("cur", ascending=False).iterrows()],
    }
    chart = {"type": "line", "x": "month", "y": "net_sales", "rows": [{"month": m, "net_sales": _r(v)} for m, v in monthly["net_sales"].items()]}
    return facts, chart


def anomaly_facts() -> tuple[dict, dict]:
    from ml.anomaly import find_anomalies

    a = find_anomalies("net", 3.0, ALL, ALL)
    found = sorted(a["anomalies"], key=lambda x: abs(x["z"]), reverse=True)
    facts = {
        "method": "Daily net sales compared with the previous 28 days; flagged when |z-score| >= 3.",
        "daysChecked": len(a["series"]["t"]), "anomaliesFound": len(found),
        "spikes": sum(1 for x in found if x["direction"] == "spike"), "drops": sum(1 for x in found if x["direction"] == "drop"),
        "largest": [{"date": x["t"], "direction": x["direction"], "netSales": _r(x["value"]), "expected": _r(x["expected"]),
                     "deviationPct": _r(x["deviationPct"]), "zScore": _r(x["z"]), "likelyDriver": x.get("driver", "")} for x in found[:8]],
        "byYear": pd.Series([x["t"][:4] for x in found]).value_counts().sort_index().to_dict() if found else {},
    }
    chart = {"type": "line", "x": "date", "y": "net_sales", "rows": [{"date": t, "net_sales": _r(v)} for t, v in zip(a["series"]["t"][-365:], a["series"]["y"][-365:])],
             "highlight": [x["t"] for x in found]}
    return facts, chart


FACTS = {"overview": overview_facts, "trend": trend_facts, "anomaly": anomaly_facts}


def report(kind: str, refresh: bool = False) -> dict:
    """Facts + LLM narrative for one preset. Raises PipelineError when the model can't be reached."""
    key = (kind, id(get_dataset()))
    with _lock:
        if not refresh and key in _cache:
            return {**_cache[key], "cached": True}
    if not llm.is_configured():
        raise PipelineError("llm_not_configured", "The AI assistant needs an OpenRouter API key: set OPENROUTER_API_KEY in analytics-service/.env and restart.")
    t0 = time.perf_counter()
    facts, chart = FACTS[kind]()
    calls: list[dict] = []
    import json

    out = _call("write_report", [{"role": "system", "content": prompts.REPORT_SYSTEM},
                                 {"role": "user", "content": f"REPORT: {KINDS[kind]}\n\nFACTS:\n{json.dumps(facts, indent=1)}"}], calls)
    text = str(out.get("report", "")).strip()
    if not text:
        raise PipelineError("llm_empty", "The AI model returned an empty report. Try again.", calls)
    result = {"kind": kind, "title": KINDS[kind], "report": text, "facts": facts, "chart": chart, "llm": _summary(calls),
              "elapsedMs": round((time.perf_counter() - t0) * 1000), "dataSource": get_dataset().source}
    with _lock:
        _cache[key] = result
    return {**result, "cached": False}
