"""Word (.docx) export: styled headings, an 'About this report' table, the AI narrative, the chart,
the result as a styled table and the generated code."""
from __future__ import annotations

import io

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from . import FOOTNOTE, ExportBody, blocks, chart_bytes, fmt_cell, meta_rows

BLUE = RGBColor(0x00, 0x5F, 0xF0)
INK = RGBColor(0x0E, 0x17, 0x26)
MUTED = RGBColor(0x5A, 0x67, 0x7D)
MAX_TABLE_ROWS = 50


def _shade(cell, hex_fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tc_pr.append(shd)


def _add_runs(par, rs) -> None:
    for text, bold, italic in rs:
        r = par.add_run(text)
        r.bold, r.italic = bold, italic


def build_docx(body: ExportBody) -> bytes:
    doc = Document()
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = Cm(2.2)
    sec.top_margin = sec.bottom_margin = Cm(2)
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = INK
    for name, size in (("Heading 1", 20), ("Heading 2", 13), ("Heading 3", 11.5)):
        st = doc.styles[name]
        st.font.color.rgb = INK if name != "Heading 1" else BLUE
        st.font.size = Pt(size)

    p = doc.add_paragraph()
    r = p.add_run("ECommerceLens · " + ("Insight report" if body.kind == "insight" else "AI analysis"))
    r.font.size, r.font.color.rgb, r.bold = Pt(9), MUTED, True
    doc.add_heading(body.title, level=1)

    # About this report
    meta = meta_rows(body)
    t = doc.add_table(rows=len(meta), cols=2)
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.LEFT
    for i, (k, v) in enumerate(meta):
        a, b = t.rows[i].cells
        a.text, b.text = k, v
        a.paragraphs[0].runs[0].bold = True
        _shade(a, "EEF3FB")
        a.width, b.width = Cm(3.6), Cm(13)
        for c in (a, b):
            c.paragraphs[0].runs[0].font.size = Pt(9)

    if body.question:
        doc.add_heading("Question", level=2)
        q = doc.add_paragraph(body.question)
        q.runs[0].italic = True

    doc.add_heading("Answer" if body.kind == "answer" else "Report", level=2)
    for kind, rs in blocks(body.answer):
        if kind == "h":
            h = doc.add_heading(level=3)
            _add_runs(h, rs)
        elif kind == "li":
            _add_runs(doc.add_paragraph(style="List Bullet"), rs)
        elif kind == "ol":
            _add_runs(doc.add_paragraph(style="List Paragraph"), rs)
        else:
            _add_runs(doc.add_paragraph(), rs)

    png = chart_bytes(body)
    if png:
        doc.add_heading("Chart", level=2)
        doc.add_picture(io.BytesIO(png), width=Cm(16.5))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        if body.caption:
            c = doc.add_paragraph(body.caption)
            c.runs[0].italic, c.runs[0].font.size, c.runs[0].font.color.rgb = True, Pt(9), MUTED

    if body.table and body.table.rows:
        cols = body.table.columns
        rows = body.table.rows[:MAX_TABLE_ROWS]
        doc.add_heading("Result data", level=2)
        tbl = doc.add_table(rows=1 + len(rows), cols=len(cols))
        tbl.style = "Table Grid"
        for j, col in enumerate(cols):
            cell = tbl.rows[0].cells[j]
            cell.text = col.replace("_", " ")
            run = cell.paragraphs[0].runs[0]
            run.bold, run.font.size, run.font.color.rgb = True, Pt(9), RGBColor(0xFF, 0xFF, 0xFF)
            _shade(cell, "005FF0")
        for i, row in enumerate(rows, start=1):
            for j, col in enumerate(cols):
                v = row.get(col)
                cell = tbl.rows[i].cells[j]
                cell.text = fmt_cell(col, v)
                par = cell.paragraphs[0]
                par.runs[0].font.size = Pt(9)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    par.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                if i % 2 == 0:
                    _shade(cell, "F4F6F9")
        if len(body.table.rows) > MAX_TABLE_ROWS:
            n = doc.add_paragraph(f"First {MAX_TABLE_ROWS} of {len(body.table.rows)} rows.")
            n.runs[0].font.size = Pt(8.5)

    if body.code:
        doc.add_heading("Generated pandas code", level=2)
        if body.plan:
            doc.add_paragraph(body.plan).runs[0].italic = True
        for line in body.code.split("\n"):
            par = doc.add_paragraph()
            par.paragraph_format.space_after = Pt(0)
            run = par.add_run(line or " ")
            run.font.name, run.font.size = "Consolas", Pt(8.5)

    f = doc.add_paragraph()
    f.paragraph_format.space_before = Pt(14)
    r = f.add_run(FOOTNOTE)
    r.font.size, r.font.color.rgb = Pt(8), MUTED

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
