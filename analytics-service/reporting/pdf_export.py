"""PDF export with fpdf2 and the app's own font (IBM Plex, SIL Open Font License, in reporting/fonts),
so symbols such as −, →, ≥ and € print correctly."""
from __future__ import annotations

import io

from fpdf import FPDF
from fpdf.enums import TextEmphasis
from fpdf.fonts import FontFace

from . import FONTS, FOOTNOTE, ExportBody, blocks, chart_bytes, fmt_cell, meta_rows

BLUE = (0, 95, 240)
INK = (14, 23, 38)
MUTED = (90, 103, 125)
MAX_TABLE_ROWS = 40


class _PDF(FPDF):
    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Plex", size=7.5)
        self.set_text_color(*MUTED)
        self.cell(0, 6, f"ECommerceLens · page {self.page_no()}/{{nb}}", align="R")


def _text(pdf: FPDF, rs, size: float = 10, indent: float = 0, bullet: str | None = None) -> None:
    pdf.set_x(pdf.l_margin + indent)
    md = ""
    for text, bold, italic in rs:
        t = text.replace("\\", "\\\\").replace("**", "").replace("__", "")
        md += f"**{t}**" if bold else f"__{t}__" if italic else t
    if bullet:
        pdf.set_font("Plex", size=size)
        pdf.cell(4, 5.2, bullet)
    pdf.set_font("Plex", size=size)
    pdf.multi_cell(0, 5.2, md, markdown=True, new_x="LMARGIN", new_y="NEXT")


def _heading(pdf: FPDF, text: str, size: float = 12.5) -> None:
    pdf.ln(3)
    pdf.set_font("Plex", "B", size)
    pdf.set_text_color(*INK)
    pdf.multi_cell(0, 6.5, text, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(0.5)


def build_pdf(body: ExportBody) -> bytes:
    pdf = _PDF(format="A4")
    pdf.set_margins(18, 16, 18)
    pdf.set_auto_page_break(True, margin=16)
    pdf.add_font("Plex", "", FONTS / "IBMPlexSans-Regular.ttf")
    pdf.add_font("Plex", "B", FONTS / "IBMPlexSans-Bold.ttf")
    pdf.add_font("Plex", "I", FONTS / "IBMPlexSans-Italic.ttf")
    pdf.add_font("Plex", "BI", FONTS / "IBMPlexSans-Bold.ttf")
    pdf.add_font("PlexMono", "", FONTS / "IBMPlexMono-Regular.ttf")
    pdf.set_title(body.title)
    pdf.set_author("ECommerceLens")
    pdf.add_page()

    pdf.set_font("Plex", "B", 8.5)
    pdf.set_text_color(*MUTED)
    pdf.cell(0, 5, "ECommerceLens · " + ("Insight report" if body.kind == "insight" else "AI analysis"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Plex", "B", 19)
    pdf.set_text_color(*BLUE)
    pdf.multi_cell(0, 9, body.title, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    pdf.set_text_color(*INK)
    with pdf.table(col_widths=(28, 146), line_height=5.2, text_align=("LEFT", "LEFT"), first_row_as_headings=False,
                   borders_layout="HORIZONTAL_LINES", padding=1.2) as t:
        for k, v in meta_rows(body):
            row = t.row()
            pdf.set_font("Plex", "", 8.5)
            row.cell(k, style=FontFace(emphasis="BOLD", size_pt=8.5, color=MUTED))
            row.cell(v, style=FontFace(emphasis=TextEmphasis.NONE, size_pt=8.5, color=INK))

    if body.question:
        _heading(pdf, "Question")
        pdf.set_font("Plex", "I", 10)
        pdf.multi_cell(0, 5.2, body.question, new_x="LMARGIN", new_y="NEXT")

    _heading(pdf, "Answer" if body.kind == "answer" else "Report")
    pdf.set_text_color(*INK)
    for kind, rs in blocks(body.answer):
        if kind == "h":
            _heading(pdf, "".join(t for t, *_ in rs), 11)
        elif kind == "li":
            _text(pdf, rs, indent=2, bullet="•")
        else:
            _text(pdf, rs)
        pdf.ln(1)

    png = chart_bytes(body)
    if png:
        _heading(pdf, "Chart")
        w = pdf.w - pdf.l_margin - pdf.r_margin
        pdf.image(io.BytesIO(png), w=w)
        if body.caption:
            pdf.set_font("Plex", "I", 8.5)
            pdf.set_text_color(*MUTED)
            pdf.multi_cell(0, 4.6, body.caption, new_x="LMARGIN", new_y="NEXT")
            pdf.set_text_color(*INK)

    if body.table and body.table.rows:
        cols = body.table.columns[:8]
        rows = body.table.rows[:MAX_TABLE_ROWS]
        _heading(pdf, "Result data")
        numeric = [isinstance(rows[0].get(c), (int, float)) and not isinstance(rows[0].get(c), bool) for c in cols]
        with pdf.table(line_height=4.8, padding=1, text_align=tuple("RIGHT" if n else "LEFT" for n in numeric),
                       headings_style=FontFace(emphasis="BOLD", color=(255, 255, 255), fill_color=BLUE, size_pt=8),
                       cell_fill_color=(244, 246, 249), cell_fill_mode="ROWS", borders_layout="NONE") as t:
            head = t.row()
            for c in cols:
                head.cell(c.replace("_", " "))
            pdf.set_font("Plex", size=8)
            for r in rows:
                row = t.row()
                for c in cols:
                    row.cell(fmt_cell(c, r.get(c)))
        if len(body.table.rows) > MAX_TABLE_ROWS or len(body.table.columns) > 8:
            pdf.set_font("Plex", "I", 8)
            pdf.cell(0, 5, f"Showing {len(rows)} of {len(body.table.rows)} rows and {len(cols)} of {len(body.table.columns)} columns.", new_x="LMARGIN", new_y="NEXT")

    if body.code:
        _heading(pdf, "Generated pandas code")
        if body.plan:
            pdf.set_font("Plex", "I", 9)
            pdf.multi_cell(0, 4.8, body.plan, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("PlexMono", size=8)
        pdf.set_fill_color(244, 246, 249)
        pdf.multi_cell(0, 4.2, body.code, fill=True, new_x="LMARGIN", new_y="NEXT")

    pdf.ln(4)
    pdf.set_font("Plex", size=7.5)
    pdf.set_text_color(*MUTED)
    pdf.multi_cell(0, 4, FOOTNOTE, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())
