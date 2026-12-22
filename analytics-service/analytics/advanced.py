"""Data for the advanced dashboard charts (Task C): geographic map, sunburst, regression scatter with a
confidence band, and the animated category race. All respond to the global filters."""
from __future__ import annotations

import numpy as np
import pandas as pd

from data.filters import Filters
from data.loader import get_dataset

from .common import group, kpis, scoped, scoped_items

# Country names in the data → ISO-3 codes the map needs.
ISO3 = {"USA": "USA", "UK": "GBR", "Germany": "DEU", "Canada": "CAN", "Australia": "AUS", "India": "IND", "UAE": "ARE"}


def geo(f: Filters) -> dict:
    """Net sales, orders, AOV, margin and return rate per country, plus the US states."""
    _, cur, _, period = scoped(f)
    rows = []
    for country, d in cur.groupby("customer_country", sort=False):
        k = kpis(d)
        rows.append({"country": country, "iso3": ISO3.get(country, country), "netSales": k["netSales"], "orders": k["orders"],
                     "aov": k["aov"], "marginPct": k["marginPct"], "returnRate": k["returnRate"], "customers": k["customers"]})
    rows.sort(key=lambda r: -r["netSales"])
    states = []
    if "customer_state" in cur.columns:
        us = cur[cur["customer_country"] == "USA"]
        g = us.groupby("customer_state").agg(netSales=("net_sales", "sum"), orders=("order_id", "size")).sort_values("netSales", ascending=False)
        states = [{"state": s, "netSales": float(r.netSales), "orders": int(r.orders)} for s, r in g.iterrows()]
    return {"period": period.to_json(), "countries": rows, "usStates": states}


def hierarchy(f: Filters) -> dict:
    """Category → subcategory → brand net sales and margin for the sunburst (order lines when available)."""
    _, cur, _, period = scoped(f)
    items = scoped_items(f)
    lines = items if items is not None else cur
    g = lines.groupby(["product_category", "product_subcategory", "brand"], observed=True).agg(netSales=("net_sales", "sum"), profit=("profit", "sum")).reset_index()
    g = g[g["netSales"] > 0]
    return {"period": period.to_json(), "rows": [
        {"category": r.product_category, "subcategory": r.product_subcategory, "brand": r.brand, "netSales": float(r.netSales),
         "marginPct": float(r.profit / r.netSales * 100)} for r in g.itertuples()]}


def discount_vs_margin(f: Filters) -> dict:
    """One point per product: average discount % against profit margin %, with an OLS line and its
    95% confidence band (for the mean), R², slope and p-value. Answers "does discounting cost margin?"."""
    _, cur, _, period = scoped(f)
    items = scoped_items(f)
    lines = items if items is not None else cur
    g = lines.groupby("product_id").agg(gross=("gross_sales", "sum"), discount=("discount_amount", "sum"), net=("net_sales", "sum"),
                                        profit=("profit", "sum"), orders=("order_id", "nunique"), category=("product_category", "first"))
    g = g[(g["gross"] > 0) & (g["net"] > 0) & (g["orders"] >= 5)]
    x = (g["discount"] / g["gross"] * 100).to_numpy()
    y = (g["profit"] / g["net"] * 100).to_numpy()
    out = {"period": period.to_json(), "points": [], "fit": None}
    if len(x) < 10:
        return out
    names = get_dataset().products.set_index("product_id")["product_name"]
    out["points"] = [{"productId": pid, "name": str(names.get(pid, pid)), "category": c, "discountPct": float(a), "marginPct": float(b), "orders": int(o)}
                     for pid, a, b, c, o in zip(g.index, x, y, g["category"], g["orders"])]
    n = len(x)
    xm, ym = x.mean(), y.mean()
    sxx = ((x - xm) ** 2).sum()
    slope = ((x - xm) * (y - ym)).sum() / sxx
    intercept = ym - slope * xm
    resid = y - (intercept + slope * x)
    s = np.sqrt((resid ** 2).sum() / (n - 2))
    grid = np.linspace(x.min(), x.max(), 40)
    se = s * np.sqrt(1 / n + (grid - xm) ** 2 / sxx)
    t = 1.96 if n > 120 else _t975(n - 2)
    r2 = 1 - (resid ** 2).sum() / ((y - ym) ** 2).sum()
    se_slope = s / np.sqrt(sxx)
    p = _two_sided_p(slope / se_slope, n - 2)
    out["fit"] = {"slope": float(slope), "intercept": float(intercept), "r2": float(r2), "pValue": p, "n": n,
                  "x": grid.round(3).tolist(), "y": (intercept + slope * grid).round(3).tolist(),
                  "lo": (intercept + slope * grid - t * se).round(3).tolist(), "hi": (intercept + slope * grid + t * se).round(3).tolist()}
    return out


def _t975(df: int) -> float:
    """97.5th percentile of Student's t (normal approximation with a small-sample correction)."""
    z = 1.959964
    return z + (z ** 3 + z) / (4 * df) + (5 * z ** 5 + 16 * z ** 3 + 3 * z) / (96 * df ** 2)


def _two_sided_p(t: float, df: int) -> float:
    """Two-sided p-value for a t statistic (normal approximation; df here is in the hundreds)."""
    from math import erfc, sqrt

    return float(erfc(abs(t) / sqrt(2)))


def category_race(f: Filters) -> dict:
    """Net sales per category for every month (or quarter for long ranges): frames for the animated chart."""
    _, cur, _, period = scoped(f)
    items = scoped_items(f)
    lines = items if items is not None else cur
    months = lines["order_date"].str[:7]
    step = "Quarter" if months.nunique() > 24 else "Month"
    if step == "Quarter":
        q = (months.str[5:7].astype(int) - 1) // 3 + 1
        key = months.str[:4] + "-Q" + q.astype(str)
    else:
        key = months
    g = lines.groupby([key, "product_category"]).agg(netSales=("net_sales", "sum"), orders=("net_sales", "size")).reset_index()
    g.columns = ["period", "category", "netSales", "orders"]
    cats = group(lines, "product_category")["key"].tolist()
    frames = []
    for p, d in g.groupby("period", sort=True):
        d = d.set_index("category").reindex(cats, fill_value=0)
        frames.append({"period": p, "categories": cats, "netSales": d["netSales"].round(2).tolist(), "lines": d["orders"].astype(int).tolist(),
                       "cumulative": None})
    run = np.zeros(len(cats))
    for fr in frames:
        run = run + np.array(fr["netSales"])
        fr["cumulative"] = run.round(2).tolist()
    return {"period": period.to_json(), "step": step, "frames": frames}
