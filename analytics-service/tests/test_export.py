"""PDF and Word export of an AI answer: valid files with the narrative, chart, data and code."""
import base64
import io
import zipfile

from PIL import Image

PNG = io.BytesIO()
Image.new("RGB", (400, 200), (0, 95, 240)).save(PNG, format="PNG")
BODY = {
    "title": "Revenue by region in 2024",
    "question": "Which region had the highest revenue in 2024?",
    "answer": "**South** had the highest revenue at **$11.0M**.\n\n### Details\n- Central: $7.3M\n- North −12% vs 2023 → lowest\n\n*Based on 2024 orders.*",
    "caption": "Net sales by region, South leads.",
    "plan": "Sum 2024 net sales by region.",
    "code": "d = orders[orders['order_date'].str[:4] == '2024']\nresult = d.groupby('region')['net_sales'].sum()",
    "chartPng": "data:image/png;base64," + base64.b64encode(PNG.getvalue()).decode(),
    "table": {"columns": ["region", "net_sales", "margin_pct"], "rows": [{"region": "South", "net_sales": 11028516.92, "margin_pct": 43.1}, {"region": "Central", "net_sales": 7334002.44, "margin_pct": 42.9}]},
    "models": ["google/gemma-4-31b-it:free"], "tokens": 5200, "scope": {"Period": "2024"},
}


def test_pdf_export(client):
    r = client.post("/export/pdf", json=BODY)
    assert r.status_code == 200 and r.mimetype == "application/pdf"
    assert r.data[:5] == b"%PDF-" and len(r.data) > 20_000  # fonts and image embedded
    assert "revenue-by-region-in-2024.pdf" in r.headers["Content-Disposition"]


def test_docx_export(client):
    r = client.post("/export/docx", json=BODY)
    assert r.status_code == 200
    z = zipfile.ZipFile(io.BytesIO(r.data))
    xml = z.read("word/document.xml").decode()
    assert "South" in xml and "Generated pandas code" in xml and "$11,028,516.92" in xml and "43.10%" in xml
    assert any(n.startswith("word/media/") for n in z.namelist())  # the chart image


def test_export_without_chart_or_table(client):
    body = {"title": "Overview", "answer": "Short report.", "kind": "insight"}
    assert client.post("/export/pdf", json=body).status_code == 200
    assert client.post("/export/docx", json=body).status_code == 200


def test_export_validation(client):
    assert client.post("/export/xlsx", json=BODY).status_code == 404
    assert client.post("/export/pdf", json={"title": "x"}).status_code == 400
