"""Executes structured query plans on the orders table. Only whitelisted metrics, columns and operators exist,
so a plan can never modify data or run arbitrary code (Development rules 5 and 6)."""
from __future__ import annotations

from typing import Literal

import pandas as pd
from pydantic import BaseModel, Field

from .loader import get_dataset

Metric = Literal["net_sales", "profit", "orders", "aov", "margin", "return_rate", "rating"]
Dimension = Literal[
    "product_category", "sales_channel", "region", "customer_segment", "payment_method", "customer_country",
    "marketing_channel", "shipping_method", "product_id", "month",
]
FILTER_COLUMNS = {"sales_channel", "region", "customer_segment", "customer_country", "product_category", "order_date"}


class PlanFilter(BaseModel):
    column: str
    op: Literal["=", "between"]
    value: str | list[str]


class QueryPlan(BaseModel):
    intent: Literal["group", "ranking", "trend", "total"]
    metric: Metric
    aggregation: Literal["sum", "avg", "count", "rate"]
    group_by: list[Dimension] = Field(default_factory=list, max_length=1)
    filters: list[PlanFilter] = Field(default_factory=list, max_length=6)
    order: Literal["desc", "asc"] | None = None
    limit: int | None = Field(default=None, ge=1, le=500)


AGG_FOR: dict[str, str] = {"orders": "count", "aov": "avg", "rating": "avg", "margin": "rate", "return_rate": "rate", "net_sales": "sum", "profit": "sum"}


def apply_filters(df: pd.DataFrame, filters: list[PlanFilter]) -> pd.DataFrame:
    for f in filters:
        if f.op == "=":
            df = df[df[f.column].astype(str) == f.value]
        else:
            lo, hi = f.value
            df = df[(df[f.column] >= lo) & (df[f.column] <= hi)]
    return df


def metric_frame(df: pd.DataFrame, key: pd.Series | str | None) -> pd.DataFrame:
    """Per-group totals plus every metric, in first-seen group order."""
    g = df.assign(_ret=(df["order_status"] == "Returned").astype(int), _rated=df["customer_rating"].notna().astype(int))
    by = g.groupby(key if key is not None else pd.Series("all", index=g.index), sort=False)
    out = pd.DataFrame({
        "orders": by.size(), "net_sales": by["net_sales"].sum(), "profit": by["profit"].sum(),
        "returned": by["_ret"].sum(), "rating_sum": by["customer_rating"].sum(), "rated": by["_rated"].sum(),
    })
    out["aov"] = out["net_sales"] / out["orders"].where(out["orders"] > 0)
    out["margin"] = out["profit"] / out["net_sales"].where(out["net_sales"] != 0) * 100
    out["return_rate"] = out["returned"] / out["orders"] * 100
    out["rating"] = out["rating_sum"] / out["rated"].where(out["rated"] > 0)
    out = out.fillna(0.0)
    out.index.name = "key"
    return out.reset_index()


def execute(plan: QueryPlan) -> tuple[pd.DataFrame, int]:
    """Returns (result frame with a `value` column, number of source rows)."""
    df = apply_filters(get_dataset().orders, plan.filters)
    if df.empty:
        return pd.DataFrame(columns=["key", "value", "orders"]), 0
    dim = plan.group_by[0] if plan.group_by else None
    key = df["order_date"].str[:7] if dim == "month" else (df[dim] if dim else None)
    res = metric_frame(df, key)
    res["value"] = res[plan.metric]
    if dim == "month":
        res = res.sort_values("key")
    elif dim:
        if plan.metric in ("margin", "return_rate", "rating", "aov"):
            res = res[res["orders"] >= 5]  # rates on tiny groups are noise
        res = res.sort_values("value", ascending=False, kind="stable")
        if plan.order == "asc":
            res = res.iloc[::-1]
        if plan.limit:
            res = res.head(plan.limit)
    return res.reset_index(drop=True), len(df)

# ---------------------------------------------------------------------------------------------
# Query modes for Task A: (1) group-by aggregation with several metrics, (2) filtered row lookup.
# Both take only whitelisted tables, columns, operators and aggregations, return a DataFrame and
# log how long they took. The LLM pipeline (Task B) and the /data/query endpoints use them.
# ---------------------------------------------------------------------------------------------
import logging  # noqa: E402
import time  # noqa: E402
from typing import Any  # noqa: E402

log = logging.getLogger("analytics.query")

Op = Literal["=", "!=", ">", ">=", "<", "<=", "in", "not in", "between", "contains"]
Agg = Literal["count", "sum", "mean", "min", "max", "median", "nunique"]
Table = Literal["orders", "order_items"]


class QueryError(ValueError):
    """A query that names an unknown column or applies an operator to the wrong type."""


class Condition(BaseModel):
    column: str = Field(max_length=60)
    op: Op
    value: Any = None


class GroupByQuery(BaseModel):
    table: Table = "orders"
    group_by: list[str] = Field(min_length=1, max_length=3)
    metrics: dict[str, list[Agg]] = Field(min_length=1, max_length=8)  # column -> aggregations
    filters: list[Condition] = Field(default_factory=list, max_length=10)
    sort_by: str | None = None
    descending: bool = True
    limit: int = Field(default=100, ge=1, le=500)


class FilterQuery(BaseModel):
    table: Table = "orders"
    filters: list[Condition] = Field(default_factory=list, max_length=10)
    columns: list[str] | None = Field(default=None, max_length=30)
    sort_by: str | None = None
    descending: bool = True
    limit: int = Field(default=50, ge=1, le=500)


def get_table(name: str) -> pd.DataFrame:
    ds = get_dataset()
    if name == "order_items":
        if ds.items is None:
            raise QueryError("order_items exists only in the real dataset (DATA_SOURCE=parquet).")
        return ds.items
    return ds.orders


def _check(df: pd.DataFrame, cols: list[str]) -> None:
    unknown = [c for c in cols if c not in df.columns]
    if unknown:
        raise QueryError(f"Unknown column(s): {', '.join(unknown)}")


def apply_conditions(df: pd.DataFrame, conds: list[Condition]) -> pd.DataFrame:
    """AND all conditions together. Values are converted to the column's type."""
    _check(df, [c.column for c in conds])
    mask = pd.Series(True, index=df.index)
    for c in conds:
        s = df[c.column]
        numeric = pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)
        conv = (lambda v: float(v)) if numeric else (lambda v: str(v))
        if pd.api.types.is_bool_dtype(s):
            conv = lambda v: str(v).lower() in ("true", "1", "yes")  # noqa: E731
        try:
            if c.op in ("in", "not in"):
                vals = [conv(v) for v in (c.value if isinstance(c.value, list) else [c.value])]
                m = s.isin(vals)
                mask &= m if c.op == "in" else ~m
            elif c.op == "between":
                lo, hi = c.value
                mask &= (s >= conv(lo)) & (s <= conv(hi))
            elif c.op == "contains":
                mask &= s.astype(str).str.contains(str(c.value), case=False, regex=False, na=False)
            else:
                v = conv(c.value)
                mask &= {"=": s == v, "!=": s != v, ">": s > v, ">=": s >= v, "<": s < v, "<=": s <= v}[c.op]
        except (TypeError, ValueError) as e:
            raise QueryError(f"Can't apply {c.op!r} to {c.column} with value {c.value!r}") from e
    return df[mask]


def run_groupby(q: GroupByQuery) -> tuple[pd.DataFrame, dict]:
    """Mode 1: filter, group by up to 3 columns and compute several aggregations per column.
    Output columns: the group columns, `row_count`, then `<column>_<agg>` for each metric."""
    t0 = time.perf_counter()
    df = get_table(q.table)
    _check(df, q.group_by + list(q.metrics))
    for col, aggs in q.metrics.items():
        if any(a in ("sum", "mean", "median") for a in aggs) and not pd.api.types.is_numeric_dtype(df[col]):
            raise QueryError(f"{col} is not numeric, so it can't be summed or averaged")
    sub = apply_conditions(df, q.filters)
    g = sub.groupby(q.group_by, dropna=False, observed=True)
    out = g.size().rename("row_count").to_frame()
    for col, aggs in q.metrics.items():
        for a in dict.fromkeys(aggs):
            out[f"{col}_{a}"] = g[col].agg(a)
    out = out.reset_index()
    sort = q.sort_by or (f"{next(iter(q.metrics))}_{q.metrics[next(iter(q.metrics))][0]}")
    if sort not in out.columns:
        raise QueryError(f"Can't sort by {sort}; choose one of {', '.join(out.columns)}")
    out = out.sort_values(sort, ascending=not q.descending, kind="stable").head(q.limit).reset_index(drop=True)
    info = {"mode": "groupby", "table": q.table, "rowsScanned": len(df), "rowsMatched": len(sub), "groups": int(g.ngroups),
            "executionMs": round((time.perf_counter() - t0) * 1000, 2)}
    log.info("groupby %s by %s: %s rows -> %s groups in %.1f ms", q.table, q.group_by, info["rowsMatched"], info["groups"], info["executionMs"])
    return out, info


def run_filter(q: FilterQuery) -> tuple[pd.DataFrame, dict]:
    """Mode 2: return the rows that match every condition (selected columns, sorted, limited)."""
    t0 = time.perf_counter()
    df = get_table(q.table)
    cols = q.columns or [c for c in df.columns if not c.startswith(("is_outlier_", "check_"))]
    _check(df, cols + ([q.sort_by] if q.sort_by else []))
    sub = apply_conditions(df, q.filters)
    if q.sort_by:
        sub = sub.sort_values(q.sort_by, ascending=not q.descending, kind="stable")
    out = sub[cols].head(q.limit).reset_index(drop=True)
    info = {"mode": "filter", "table": q.table, "rowsScanned": len(df), "rowsMatched": len(sub), "returned": len(out),
            "executionMs": round((time.perf_counter() - t0) * 1000, 2)}
    log.info("filter %s: %s of %s rows matched in %.1f ms", q.table, info["rowsMatched"], info["rowsScanned"], info["executionMs"])
    return out, info
