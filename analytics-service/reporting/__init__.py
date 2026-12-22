"""Report export (Task C): AI answers and insight reports as PDF or Word, with dataset information,
scope, the AI narrative, the chart image, the result table and the generated code.

The browser sends the content it shows (including a PNG of the chart made by Plotly); the server
adds the dataset facts and builds the file, so both formats contain exactly the same things.
"""
from __future__ import annotations

import base64
import re
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, Field

FONTS = Path(__file__).parent / "fonts"


class ExportTable(BaseModel):
    columns: list[str] = Field(max_length=30)
    rows: list[dict] = Field(max_length=500)


class ExportBody(BaseModel):
    kind: str = Field(default="answer", pattern="^(answer|insight)$")
    title: str = Field(min_length=1, max_length=200)
    question: str | None = Field(default=None, max_length=2000)
    answer: str = Field(min_length=1, max_length=20000)  # Markdown
    caption: str | None = Field(default=None, max_length=1000)
    plan: str | None = Field(default=None, max_length=2000)
    code: str | None = Field(default=None, max_length=8000)
    chartPng: str | None = Field(default=None, max_length=4_000_000)  # data URL or base64
    table: ExportTable | None = None
    models: list[str] = Field(default_factory=list, max_length=10)
    tokens: int | None = None
    scope: dict[str, str] = Field(default_factory=dict)  # filters or period shown with the result


def chart_bytes(body: ExportBody) -> bytes | None:
    """Decode the chart PNG sent by the browser; None if missing or not a PNG."""
    if not body.chartPng:
        return None
    raw = body.chartPng.split(",", 1)[1] if body.chartPng.startswith("data:") else body.chartPng
    try:
        data = base64.b64decode(raw, validate=True)
    except ValueError:
        return None
    return data if data[:8] == b"\x89PNG\r\n\x1a\n" else None


def dataset_facts() -> list[tuple[str, str]]:
    """Rows for the 'About this report' table."""
    from data.loader import get_dataset

    ds = get_dataset()
    src = "Cleaned real dataset (Parquet)" if ds.is_real else "Generated demo sample"
    facts = [
        ("Dataset", "E-Commerce Sales and Customer Analytics (Kaggle), cleaned and anonymised" if ds.is_real else "ECommerceLens demo sample"),
        ("Source", f"{src} · {len(ds.orders):,} orders" + (f" · {len(ds.items):,} order lines" if ds.items is not None else "")),
        ("Date range", f"{ds.min_date} to {ds.max_date}"),
    ]
    return facts


def meta_rows(body: ExportBody) -> list[tuple[str, str]]:
    rows = [("Generated", datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC"))]
    rows += dataset_facts()
    rows.append(("Scope", ", ".join(f"{k}: {v}" for k, v in body.scope.items()) if body.scope else "Whole dataset unless the question names a period or group"))
    if body.models:
        rows.append(("AI model", ", ".join(body.models) + (f" · {body.tokens:,} tokens" if body.tokens else "")))
    return rows


# ---- Markdown → blocks (headings, bullets, numbered items, paragraphs; **bold** and *italic* runs) ----
Run = tuple[str, bool, bool]  # text, bold, italic


def runs(text: str) -> list[Run]:
    out: list[Run] = []
    pos = 0
    for m in re.finditer(r"\*\*(.+?)\*\*|`([^`]+)`|(?<![\w*])[*_]([^*_\s][^*_]*?)[*_](?![\w*])", text):
        if m.start() > pos:
            out.append((text[pos:m.start()], False, False))
        if m.group(1) is not None:
            out.append((m.group(1), True, False))
        elif m.group(2) is not None:
            out.append((m.group(2), False, False))
        else:
            out.append((m.group(3), False, True))
        pos = m.end()
    if pos < len(text):
        out.append((text[pos:], False, False))
    return out


def blocks(md: str) -> list[tuple[str, list[Run]]]:
    """[(kind, runs)] with kind in h, li, ol, p."""
    out: list[tuple[str, list[Run]]] = []
    para: list[str] = []

    def flush():
        if para:
            out.append(("p", runs(" ".join(para))))
            para.clear()

    for line in md.replace("\r", "").split("\n"):
        s = line.strip()
        if not s:
            flush()
            continue
        if m := re.match(r"^#{1,4}\s+(.*)$", s):
            flush()
            out.append(("h", runs(m.group(1))))
        elif m := re.match(r"^[-*•]\s+(.*)$", s):
            flush()
            out.append(("li", runs(m.group(1))))
        elif m := re.match(r"^(\d+)[.)]\s+(.*)$", s):
            flush()
            out.append(("ol", runs(f"{m.group(1)}. {m.group(2)}")))
        elif re.match(r"^\|?\s*:?-{2,}", s):
            continue  # Markdown table separator: tables are exported from the result data instead
        else:
            para.append(s.strip("|").replace("|", " · ") if s.startswith("|") else s)
    flush()
    return out


def fmt_cell(col: str, v) -> str:
    if v is None:
        return "–"
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, (int, float)):
        if re.search(r"pct|percent|rate|margin|share", col, re.I):
            return f"{v:,.2f}%"
        if re.search(r"sales|revenue|profit|value|cost|aov|discount|spend|amount|price", col, re.I):
            return f"${v:,.2f}"
        return f"{v:,.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else f"{v:,}"
    return str(v)


def filename(body: ExportBody, ext: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", body.title.lower()).strip("-")[:60] or "report"
    return f"ecommercelens-{slug}.{ext}"


FOOTNOTE = ("Figures were computed with pandas on the dataset described above. The narrative was written by an AI model "
            "from those figures; check important numbers against the result table.")
