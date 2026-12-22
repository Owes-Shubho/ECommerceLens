"""Tests on the real, cleaned dataset (data/processed). Skipped when it has not been built.

The expected totals come from the publisher's dataset_statistics.csv, so these tests prove the
cleaning kept every order and every dollar.
"""
import time

import pytest

from config import Config
from data import loader
from data.loader import load_parquet, parquet_ready

pytestmark = pytest.mark.skipif(not parquet_ready(), reason="run `python -m data.cleaner` to build data/processed")


@pytest.fixture(scope="module")
def real(request):
    """Point get_dataset() at the Parquet files for this module, then restore the demo data."""
    old = Config.DATA_SOURCE
    Config.DATA_SOURCE = "parquet"
    loader.get_dataset.cache_clear()
    yield loader.get_dataset()
    Config.DATA_SOURCE = old
    loader.get_dataset.cache_clear()


@pytest.fixture(scope="module")
def client(real):
    from app import create_app
    return create_app().test_client()


def data(resp):
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()["data"]


def test_totals_match_publisher(real):
    o = real.orders
    assert len(o) == 138116 and o["order_id"].is_unique
    assert round(o["net_sales"].sum(), 2) == 177134263.74
    assert round(o["profit"].sum(), 2) == 76146395.76
    assert round(o["net_sales"].mean(), 2) == 1282.50
    assert round((o["order_status"] == "Returned").mean() * 100, 2) == 6.85
    assert round((o["order_status"] == "Cancelled").mean() * 100, 2) == 6.08
    assert round(o["customer_rating"].mean(), 2) == 3.68
    assert o["customer_id"].nunique() == 24911
    assert (real.min_date, real.max_date) == ("2021-01-01", "2025-12-31")


def test_order_lines_add_up_to_orders(real):
    assert round(real.items["net_sales"].sum(), 2) == 177134263.74
    assert round(real.items["profit"].sum(), 2) == 76146395.76
    assert set(real.items["order_id"]) <= set(real.orders["order_id"])


def test_no_personal_data_stored(real):
    pii = {"customer_name", "customer_postal_code", "customer_city", "customer_review"}
    for df in (real.orders, real.items, real.customers, real.products):
        assert not pii & set(df.columns)


def test_cleaning_report(real):
    r = real.report
    assert {c["check"]: c["passRate"] for c in r["checks"]}["Items add up to the order"] == 100.0
    assert any(s["step"] == "Resolve reused order ids" and s["affected"] > 0 for s in r["steps"])
    assert len([s for s in r["steps"] if s["table"] == "orders"]) >= 2  # at least two cleaning steps


def test_health_and_overview_use_real_data(client):
    h = data(client.get("/health"))
    assert h["dataSource"] == "parquet" and h["orders"] == 138116
    d = data(client.get("/analytics/overview?range=All"))
    assert d["kpis"]["orders"]["value"] == 138116
    assert round(d["kpis"]["netSales"]["value"], 2) == 177134263.74
    assert round(d["kpis"]["aov"]["value"], 2) == 1282.50
    assert round(sum(c["netSales"] for c in d["byCategory"]), 2) == 177134263.74  # from order lines, no double counting


def test_all_pages_work_on_real_data(client):
    for path in ["/analytics/sales?granularity=Month&range=All", "/analytics/customers", "/analytics/products?focusCategory=Electronics",
                 "/analytics/operations", "/analytics/compare?dimension=channel&a=Website&b=Mobile%20App", "/ml/anomalies?metric=orders",
                 "/data/profile", "/data/schema?table=order_items"]:
        assert data(client.get(path))


def test_quality_card(client):
    q = data(client.get("/data/quality"))
    assert q["source"] == "parquet" and 90 <= q["score"] <= 100
    assert {t["name"] for t in q["tables"]} == {"orders", "order_items", "customers", "products"}
    assert {m["column"] for m in q["missing"]} >= {"customer_rating", "delivery_days"}
    assert all(o["count"] >= 0 and o["upper"] > o["lower"] for o in q["outliers"])
    assert "customer_name" in q["piiRemoved"]


def test_schema_inspection(client):
    s = data(client.get("/data/schema?table=orders"))
    cols = {c["name"]: c for c in s["columns"]}
    assert s["rows"] == 138116
    assert cols["sales_channel"]["values"] == ["Marketplace", "Mobile App", "Social Media", "Website"]
    assert cols["customer_rating"]["nulls"] == 24557 and cols["net_sales"]["kind"] == "number"
    assert "samples" in cols["region"] and not any(c.startswith("is_outlier_") for c in cols)


def test_groupby_mode(client):
    body = {"group_by": ["region"], "metrics": {"net_sales": ["sum", "mean", "max"], "order_id": ["count"]},
            "filters": [{"column": "order_date", "op": "between", "value": ["2025-01-01", "2025-12-31"]}]}
    d = data(client.post("/data/query/groupby", json=body))
    assert d["columns"][:3] == ["region", "row_count", "net_sales_sum"]
    assert d["rows"][0]["region"] == "South"  # sorted by net_sales_sum, largest first
    assert d["info"]["rowsScanned"] == 138116 and d["info"]["executionMs"] >= 0


def test_filter_mode(client):
    body = {"filters": [{"column": "sales_channel", "op": "=", "value": "Website"}, {"column": "net_sales", "op": ">", "value": 10000}],
            "columns": ["order_id", "order_date", "net_sales"], "sort_by": "net_sales", "limit": 5}
    d = data(client.post("/data/query/filter", json=body))
    assert len(d["rows"]) == 5 and all(r["net_sales"] > 10000 for r in d["rows"])
    assert d["rows"][0]["net_sales"] >= d["rows"][-1]["net_sales"]


def test_bad_query_is_rejected(client):
    r = client.post("/data/query/groupby", json={"group_by": ["no_such_column"], "metrics": {"net_sales": ["sum"]}})
    assert r.status_code == 400 and r.get_json()["error"]["code"] == "invalid_query"


def test_filtered_aggregation_under_500ms(real):
    from data.query_engine import Condition, GroupByQuery, run_groupby
    q = GroupByQuery(group_by=["product_category"], table="order_items", metrics={"net_sales": ["sum", "mean"], "profit": ["sum"]},
                     filters=[Condition(column="region", op="=", value="South"), Condition(column="sales_channel", op="in", value=["Website", "Mobile App"]),
                              Condition(column="order_date", op=">=", value="2024-01-01")])
    run_groupby(q)  # warm-up
    t0 = time.perf_counter()
    for _ in range(5):
        run_groupby(q)
    assert (time.perf_counter() - t0) / 5 * 1000 < 500


def test_parquet_loads_fast():
    t0 = time.perf_counter()
    load_parquet()
    assert time.perf_counter() - t0 < 5


def test_advanced_chart_data(client):
    g = data(client.get("/analytics/geo?range=All"))
    assert {c["iso3"] for c in g["countries"]} == {"USA", "GBR", "DEU", "CAN", "AUS", "IND", "ARE"} and g["usStates"]
    assert round(sum(c["netSales"] for c in g["countries"]), 2) == 177134263.74
    h = data(client.get("/analytics/hierarchy?range=All"))
    assert round(sum(r["netSales"] for r in h["rows"]), 2) == 177134263.74
    r = data(client.get("/analytics/discount-margin?range=1Y"))
    assert len(r["points"]) > 500 and r["fit"]["n"] == len(r["points"]) and r["fit"]["lo"][0] < r["fit"]["y"][0] < r["fit"]["hi"][0]
    c = data(client.get("/analytics/category-race?range=1Y"))
    assert c["step"] == "Month" and len(c["frames"]) == 12 and len(c["frames"][0]["categories"]) == 15
    assert client.get("/analytics/nope").status_code == 404
