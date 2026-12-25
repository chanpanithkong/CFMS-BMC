from datetime import datetime, timezone
from html import escape
import io
import os
from typing import Any
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet

_FONT_REGISTERED = False
_FONT_NAME = "Helvetica"


def _ensure_font() -> str:
    global _FONT_REGISTERED, _FONT_NAME
    if _FONT_REGISTERED:
        return _FONT_NAME
    candidates = [
        "/usr/share/fonts/truetype/noto/NotoSansKhmer-Regular.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "C:/Windows/Fonts/LeelawUI.ttf",
        "C:/Windows/Fonts/KhmerUI.ttf",
        "C:/Windows/Fonts/arialuni.ttf",
    ]
    for path in candidates:
        if os.path.exists(path) and path.lower().endswith(".ttf"):
            try:
                pdfmetrics.registerFont(TTFont("KhmerCapable", path))
                _FONT_NAME = "KhmerCapable"
                break
            except Exception:
                continue
    _FONT_REGISTERED = True
    return _FONT_NAME


def render_report_pdf(
    title: str,
    subtitle: str,
    columns: list[str],
    rows: list[dict[str, Any]],
    summary: dict[str, Any] | None = None,
) -> bytes:
    font_name = _ensure_font()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=title,
    )
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("H1", parent=styles["Heading1"], fontName=font_name, fontSize=15, textColor=colors.HexColor("#0f172a"))
    sub = ParagraphStyle("Sub", parent=styles["Normal"], fontName=font_name, fontSize=9, textColor=colors.HexColor("#475569"))
    cell_style = ParagraphStyle("Cell", parent=styles["Normal"], fontName=font_name, fontSize=8, leading=10)
    hdr_style = ParagraphStyle("Hdr", parent=styles["Normal"], fontName=font_name, fontSize=8, leading=10, textColor=colors.white)

    story: list[Any] = [
        Paragraph(f"ICT BMC Café & F&B POS — {title}", h1),
        Spacer(1, 2 * mm),
        Paragraph(subtitle, sub),
        Spacer(1, 4 * mm),
    ]

    if summary:
        sum_text = " · ".join(f"<b>{k}:</b> {v}" for k, v in summary.items())
        story.append(Paragraph(sum_text, sub))
        story.append(Spacer(1, 4 * mm))

    cols = columns or (list(rows[0].keys()) if rows else ["Status"])
    table_data: list[list[Any]] = [[Paragraph(str(c).replace("_", " ").title(), hdr_style) for c in cols]]
    for r in rows:
        table_data.append([Paragraph(escape("—" if r.get(c) is None else str(r[c])), cell_style) for c in cols])
    if not rows:
        table_data.append([Paragraph("No records in selected filter window", cell_style)] + [Paragraph("", cell_style) for _ in cols[1:]])

    avail_w = 182 * mm
    col_w = avail_w / max(1, len(cols))
    tbl = Table(table_data, colWidths=[col_w for _ in cols], repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(tbl)
    story.append(Spacer(1, 5 * mm))
    story.append(
        Paragraph(
            f"Generated UTC: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} · ICT BMC Hospitality Suite",
            sub,
        )
    )
    doc.build(story)
    return buf.getvalue()


def render_receipt_80mm_pdf(receipt_no: str, snapshot: dict[str, Any], is_reprint: bool = False) -> bytes:
    """The receipt as it was issued, on one 80 mm strip as long as its content."""
    font = _ensure_font()
    width = 80 * mm
    margin = 4 * mm
    inner = width - 2 * margin
    base = getSampleStyleSheet()["Normal"]
    head = ParagraphStyle("RT", parent=base, fontName=font, fontSize=10, leading=14, alignment=1)
    text = ParagraphStyle("RM", parent=base, fontName=font, fontSize=7.5, leading=10.5)
    small = ParagraphStyle("RS", parent=text, fontSize=6.5, leading=9, leftIndent=3 * mm)
    right = ParagraphStyle("RR", parent=text, alignment=2)
    centre = ParagraphStyle("RC", parent=text, alignment=1)
    currency = str(snapshot.get("currency", "USD"))

    def rows(pairs: list[tuple[Any, Any]], first: float, rule: bool = False) -> Table:
        table = Table(pairs, colWidths=[inner * first, inner * (1 - first)])
        style = [
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 1),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ]
        if rule:
            style += [("LINEABOVE", (0, 0), (-1, 0), 0.5, colors.black), ("LINEABOVE", (0, -1), (-1, -1), 0.5, colors.black)]
        table.setStyle(TableStyle(style))
        return table

    story: list[Any] = [Paragraph(escape(str(snapshot.get("outlet_name", ""))), head)]
    if snapshot.get("outlet_name_km"):
        story.append(Paragraph(escape(str(snapshot["outlet_name_km"])), head))
    if is_reprint:
        story.append(Paragraph("*** DUPLICATE REPRINT ***", head))
    story += [
        Spacer(1, 2 * mm),
        Paragraph(f"Receipt: {escape(receipt_no)}", text),
        Paragraph(f"Trading date: {escape(str(snapshot.get('business_date', '')))} · {escape(str(snapshot.get('channel', '')).replace('_', ' '))}", text),
    ]
    if snapshot.get("pickup_no"):
        story.append(Paragraph(f"Pickup code: {escape(str(snapshot['pickup_no']))}", text))
    if snapshot.get("share_of"):
        story.append(Paragraph(f"Share of bill {escape(str(snapshot['share_of']))} ({currency} {escape(str(snapshot.get('share_of_total', '')))})", text))
    story.append(Spacer(1, 2 * mm))

    for line in snapshot.get("lines", []):
        name = f"{line.get('quantity', '1')} × {line.get('label_en', '')} {line.get('size_code') or ''}".strip()
        amount = "Free" if line.get("complimentary") else str(line.get("gross", ""))
        story.append(rows([(Paragraph(escape(name), text), Paragraph(escape(amount), right))], 0.76))
        details = [str(line[k]) for k in ("label_km",) if line.get(k)] + [str(o) for o in line.get("options", []) if o]
        if details:
            story.append(Paragraph(escape(" · ".join(details)), small))
    story.append(Spacer(1, 1.5 * mm))

    totals = [("Subtotal", snapshot.get("subtotal"))]
    if float(snapshot.get("discount") or 0):
        totals.append(("Discount", f"-{snapshot['discount']}"))
    totals += [("Service", snapshot.get("service")), ("Tax", snapshot.get("tax")), (f"Total {currency}", snapshot.get("total"))]
    story.append(rows([(Paragraph(label, text), Paragraph(escape(str(value or "0.00")), right)) for label, value in totals], 0.6, rule=True))
    for t in snapshot.get("tenders", []):
        method = f"{str(t.get('method', '')).upper()} ({t.get('currency', currency)})"
        change = f", change {t['change']}" if float(t.get("change") or 0) else ""
        story.append(Paragraph(escape(f"Paid {method}: {currency} {t.get('applied')}{change}"), text))
    for key in ("footer_en", "footer_km"):
        if snapshot.get(key):
            story += [Spacer(1, 1.5 * mm), Paragraph(escape(str(snapshot[key])), centre)]

    height = sum(f.wrap(inner, 10000 * mm)[1] + f.getSpaceBefore() + f.getSpaceAfter() for f in story) + 2 * margin + 12 * mm
    buf = io.BytesIO()
    SimpleDocTemplate(
        buf,
        pagesize=(width, max(height, 80 * mm)),
        leftMargin=margin - 6,
        rightMargin=margin - 6,
        topMargin=margin,
        bottomMargin=margin,
        title=f"Receipt {receipt_no}",
    ).build(story)
    return buf.getvalue()
