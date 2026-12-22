"""Schema metadata: a column dictionary used by the /schema endpoint and by the AI layer's schema retrieval."""
from __future__ import annotations

COLUMNS: list[dict] = [
    {"name": "order_id", "type": "text", "role": "id", "description": "Unique order identifier (ORD-…)."},
    {"name": "order_date", "type": "date", "role": "time", "description": "Date the order was placed (YYYY-MM-DD)."},
    {"name": "order_status", "type": "category", "role": "dimension", "description": "Completed, Returned, Cancelled or Pending."},
    {"name": "sales_channel", "type": "category", "role": "dimension", "description": "Mobile App, Website, Marketplace or Social Media.", "synonyms": ["channel", "platform", "store type"]},
    {"name": "customer_id", "type": "text", "role": "id", "description": "Customer identifier (CUST-…)."},
    {"name": "customer_segment", "type": "category", "role": "dimension", "description": "Consumer, Premium, VIP or Business.", "synonyms": ["segment", "tier"]},
    {"name": "region", "type": "category", "role": "dimension", "description": "Sales region: South, Central, West, East, North.", "synonyms": ["area", "territory"]},
    {"name": "customer_country", "type": "category", "role": "dimension", "description": "Customer's country.", "synonyms": ["country", "nation"]},
    {"name": "product_id", "type": "text", "role": "id", "description": "Product identifier (PROD-…)."},
    {"name": "product_category", "type": "category", "role": "dimension", "description": "One of 15 product categories.", "synonyms": ["category", "department", "dept"]},
    {"name": "product_subcategory", "type": "category", "role": "dimension", "description": "Product subcategory (8 per category)."},
    {"name": "brand", "type": "category", "role": "dimension", "description": "Product brand."},
    {"name": "payment_method", "type": "category", "role": "dimension", "description": "Card, PayPal, wallet, cash on delivery, BNPL or bank transfer.", "synonyms": ["payment"]},
    {"name": "shipping_method", "type": "category", "role": "dimension", "description": "Same Day, Express, Standard or Economy.", "synonyms": ["shipping", "delivery method"]},
    {"name": "warehouse", "type": "category", "role": "dimension", "description": "Fulfilling warehouse (WH-001…WH-020)."},
    {"name": "delivery_days", "type": "number", "role": "measure", "description": "Days from order to delivery."},
    {"name": "delivery_status", "type": "category", "role": "dimension", "description": "On Time, Early, Delayed or Cancelled."},
    {"name": "return_reason", "type": "category", "role": "dimension", "description": "Why the order was returned (blank otherwise)."},
    {"name": "customer_rating", "type": "number", "role": "measure", "description": "Rating 1–5 (blank for cancelled orders)."},
    {"name": "marketing_channel", "type": "category", "role": "dimension", "description": "Acquisition source of the order.", "synonyms": ["marketing", "campaign", "traffic source"]},
    {"name": "quantity", "type": "number", "role": "measure", "description": "Units in the order."},
    {"name": "gross_sales", "type": "money", "role": "measure", "description": "Order value before discount."},
    {"name": "discount_amount", "type": "money", "role": "measure", "description": "Discount given."},
    {"name": "net_sales", "type": "money", "role": "measure", "description": "Revenue after discount; zero for cancelled and returned orders.", "synonyms": ["revenue", "sales", "turnover"]},
    {"name": "product_cost", "type": "money", "role": "measure", "description": "Cost of goods for the order."},
    {"name": "profit", "type": "money", "role": "measure", "description": "Net sales minus product cost."},
    {"name": "is_repeat_customer", "type": "boolean", "role": "dimension", "description": "True if the customer had ordered before."},
]

PII_COLUMNS = {"customer_name", "customer_postal_code", "customer_review", "customer_city", "customer_email", "customer_phone"}


# Columns that exist only in the real (cleaned) orders table.
REAL_ONLY_COLUMNS: list[dict] = [
    {"name": "order_time", "type": "text", "role": "time", "description": "Time of day the order was placed (HH:MM:SS)."},
    {"name": "order_hour", "type": "number", "role": "dimension", "description": "Hour of day 0–23, derived from order_time.", "synonyms": ["hour", "time of day"]},
    {"name": "customer_age", "type": "number", "role": "dimension", "description": "Customer age in years (18–74).", "synonyms": ["age"]},
    {"name": "gender", "type": "category", "role": "dimension", "description": "Female, Male or Non-Binary."},
    {"name": "customer_type", "type": "category", "role": "dimension", "description": "New, Returning or Loyal."},
    {"name": "customer_state", "type": "category", "role": "dimension", "description": "State or province of the customer.", "synonyms": ["state", "province"]},
    {"name": "payment_status", "type": "category", "role": "dimension", "description": "Paid, Pending, Failed or Refunded."},
    {"name": "currency", "type": "category", "role": "dimension", "description": "Customer's local currency label; amounts are on one USD scale."},
    {"name": "estimated_delivery_days", "type": "number", "role": "measure", "description": "Promised delivery time in days (blank if not delivered)."},
    {"name": "return_status", "type": "category", "role": "dimension", "description": "Returned or Not Returned."},
    {"name": "review_sentiment", "type": "category", "role": "dimension", "description": "Positive, Neutral or Negative (blank if not delivered).", "synonyms": ["sentiment"]},
    {"name": "campaign_name", "type": "category", "role": "dimension", "description": "Marketing campaign, or None."},
    {"name": "coupon_code", "type": "category", "role": "dimension", "description": "Coupon used, or None."},
    {"name": "has_coupon", "type": "boolean", "role": "dimension", "description": "True if a coupon was used."},
    {"name": "loyalty_points_earned", "type": "number", "role": "measure", "description": "Loyalty points earned on the order."},
    {"name": "loyalty_points_redeemed", "type": "number", "role": "measure", "description": "Loyalty points spent on the order."},
    {"name": "tax_amount", "type": "money", "role": "measure", "description": "Tax charged.", "synonyms": ["tax"]},
    {"name": "shipping_cost", "type": "money", "role": "measure", "description": "Shipping charged to the customer.", "synonyms": ["shipping fee", "delivery cost"]},
    {"name": "profit_margin_percentage", "type": "number", "role": "measure", "description": "Profit as a % of net sales for the order."},
    {"name": "customer_lifetime_value", "type": "money", "role": "measure", "description": "Customer lifetime value (CLV) at the time of the order.", "synonyms": ["clv", "ltv", "lifetime value"]},
    {"name": "customer_order_count", "type": "number", "role": "measure", "description": "How many orders the customer has placed."},
    {"name": "items_count", "type": "number", "role": "measure", "description": "Product lines in the order."},
    {"name": "categories_count", "type": "number", "role": "measure", "description": "Distinct product categories in the order."},
]

# In the real data net_sales is kept for every order, as the publisher's totals do.
REAL_NOTES = {
    "net_sales": "Revenue = gross_sales − discount_amount + tax_amount + shipping_cost. Kept for every order status, as in the source.",
    "profit": "net_sales − product_cost − shipping_cost.",
    "product_id": "The order's primary product (its largest line). Use order_items for every product in an order.",
    "product_category": "Category of the order's primary product. Category totals use order_items.",
}


def schema_summary() -> dict:
    from .loader import get_dataset

    ds = get_dataset()
    cols = [dict(c) for c in COLUMNS]
    if ds.is_real:
        for c in cols:
            if c["name"] in REAL_NOTES:
                c["description"] = REAL_NOTES[c["name"]]
        cols += REAL_ONLY_COLUMNS
    names = set(ds.orders.columns)
    return {"table": "orders", "source": ds.source, "columns": [c for c in cols if c["name"] in names], "piiColumns": sorted(PII_COLUMNS)}


def _kind(s) -> str:
    import pandas as pd

    if pd.api.types.is_bool_dtype(s):
        return "boolean"
    if pd.api.types.is_numeric_dtype(s):
        return "number"
    if s.name in ("order_date",):
        return "date"
    return "category" if s.nunique(dropna=True) <= 50 else "text"


def inspect_schema(df, samples: int = 3, table: str = "orders") -> dict:
    """Schema inspection for a DataFrame, as JSON for the LLM and the UI.

    Per column: name, pandas dtype, kind (number / category / text / date / boolean), unique count,
    null count and %, and up to `samples` example values. Personal-data columns never show examples.
    Numeric columns add min, max and mean; low-cardinality columns list every allowed value,
    so the model can map words like "mobile" to the exact value "Mobile App".
    """
    import pandas as pd

    described = {c["name"]: c for c in COLUMNS + REAL_ONLY_COLUMNS}
    n = len(df)
    out = []
    for name in df.columns:
        if name.startswith(("is_outlier_", "check_")):
            continue  # internal quality flags
        s = df[name]
        kind = _kind(s)
        col = {
            "name": name, "dtype": str(s.dtype), "kind": kind,
            "unique": int(s.nunique(dropna=True)), "nulls": int(s.isna().sum()),
            "nullPct": round(float(s.isna().mean() * 100), 2) if n else 0.0,
        }
        meta = described.get(name)
        if meta:
            col["description"] = REAL_NOTES.get(name, meta["description"])
            if meta.get("synonyms"):
                col["synonyms"] = meta["synonyms"]
        if name in PII_COLUMNS:
            col["pii"] = True
        else:
            vals = s.dropna()
            col["samples"] = [v.item() if hasattr(v, "item") else v for v in vals.drop_duplicates().head(samples).tolist()]
            if kind == "category":
                col["values"] = sorted(str(v) for v in vals.unique())
            if kind == "number" and len(vals):
                col["min"], col["max"], col["mean"] = float(vals.min()), float(vals.max()), round(float(vals.mean()), 4)
            if kind == "date" and len(vals):
                col["min"], col["max"] = str(vals.min()), str(vals.max())
        out.append(col)
    return {"table": table, "rows": n, "columns": out}
