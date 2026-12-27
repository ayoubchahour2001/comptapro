"""Exports Excel et PDF des états (balance, grand livre, bilan, CPC)."""
import io
from decimal import Decimal

from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.ledger.imports import AMOUNT_FMT, HEAD_FILL, HEAD_FONT, xlsx_response

INK = colors.HexColor("#0F2624")
CREAM = colors.HexColor("#F5EFE1")
BAND = colors.HexColor("#E3EFEC")
LINE = colors.HexColor("#D9D4C7")


def fmt(v):
    """12 500,50 — vide si zéro."""
    if v is None or v == 0:
        return ""
    s = f"{Decimal(v):,.2f}".replace(",", " ").replace(".", ",")
    return s


def fmt0(v):
    return fmt(v) or "0,00"


# ---------------------------------------------------------------- Excel

def xlsx(title, entete, headers, rows, widths, money_cols, bold_rows=()):
    wb = Workbook()
    ws = wb.active
    ws.title = title[:30]
    ws.append([title])
    ws["A1"].font = Font(bold=True, size=14)
    for line in entete:
        ws.append([line])
    ws.append([])
    hr = ws.max_row + 1
    ws.append(headers)
    for i, w in enumerate(widths, start=1):
        c = ws.cell(row=hr, column=i)
        c.fill, c.font = HEAD_FILL, HEAD_FONT
        ws.column_dimensions[c.column_letter].width = w
    ws.freeze_panes = ws.cell(row=hr + 1, column=1)
    for idx, r in enumerate(rows):
        ws.append([float(v) if isinstance(v, Decimal) else v for v in r])
        row = ws.max_row
        for col in money_cols:
            ws.cell(row=row, column=col + 1).number_format = AMOUNT_FMT
        if idx in bold_rows:
            for col in range(1, len(headers) + 1):
                ws.cell(row=row, column=col).font = Font(bold=True)
                ws.cell(row=row, column=col).fill = PatternFill("solid", fgColor="E3EFEC")
    return wb


# ---------------------------------------------------------------- PDF

def pdf(title, entete, headers, rows, widths_mm, money_cols, bold_rows=(), band_rows=(), paysage=False):
    buf = io.BytesIO()
    size = landscape(A4) if paysage else A4
    doc = SimpleDocTemplate(buf, pagesize=size, leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm, title=title)
    styles = {
        "t": ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=14, textColor=INK, spaceAfter=2 * mm),
        "s": ParagraphStyle("s", fontName="Helvetica", fontSize=8.5, textColor=colors.HexColor("#4B5653"), leading=11),
        "c": ParagraphStyle("c", fontName="Helvetica", fontSize=7.6, leading=9.2),
    }
    story = [Paragraph(title, styles["t"])]
    for line in entete:
        story.append(Paragraph(line, styles["s"]))
    story.append(Spacer(1, 4 * mm))
    data = [headers] + [[Paragraph(str(v), styles["c"]) if (i not in money_cols and isinstance(v, str) and len(v) > 40)
                         else (fmt(v) if i in money_cols and not isinstance(v, str) else (v if v is not None else ""))
                         for i, v in enumerate(r)] for r in rows]
    t = Table(data, colWidths=[w * mm for w in widths_mm], repeatRows=1)
    style = [
        ("FONT", (0, 0), (-1, -1), "Helvetica", 7.6),
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7.6),
        ("BACKGROUND", (0, 0), (-1, 0), INK),
        ("TEXTCOLOR", (0, 0), (-1, 0), CREAM),
        ("LINEBELOW", (0, 1), (-1, -1), 0.25, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2),
    ]
    for c in money_cols:
        style.append(("ALIGN", (c, 0), (c, -1), "RIGHT"))
    for r in bold_rows:
        style += [("FONT", (0, r + 1), (-1, r + 1), "Helvetica-Bold", 7.6), ("BACKGROUND", (0, r + 1), (-1, r + 1), BAND)]
    for r in band_rows:
        style += [("FONT", (0, r + 1), (-1, r + 1), "Helvetica-Bold", 7.8),
                  ("BACKGROUND", (0, r + 1), (-1, r + 1), INK), ("TEXTCOLOR", (0, r + 1), (-1, r + 1), CREAM)]
    t.setStyle(TableStyle(style))
    story.append(t)

    def footer(canvas, doc_):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#7A8481"))
        canvas.drawString(12 * mm, 8 * mm, f"Édité le {timezone.localtime():%d/%m/%Y à %H:%M}")
        canvas.drawRightString(size[0] - 12 * mm, 8 * mm, f"Page {doc_.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    resp = HttpResponse(buf.getvalue(), content_type="application/pdf")
    return resp


def send(resp, filename):
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp


def send_xlsx(wb, filename):
    return xlsx_response(wb, filename)
