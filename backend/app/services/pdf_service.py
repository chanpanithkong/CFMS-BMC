from datetime import datetime, timezone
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
    for r in rows[:300]:
        table_data.append([Paragraph(str(r.get(c, "—")), cell_style) for c in cols])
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
    font_name = _ensure_font()
    buf = io.BytesIO()
    page_w = 80 * mm
    page_h = 200 * mm
    doc = SimpleDocTemplate(
        buf,
        pagesize=(page_w, page_h),
        leftMargin=4 * mm,
        rightMargin=4 * mm,
        topMargin=5 * mm,
        bottomMargin=5 * mm,
        title=f"Receipt {receipt_no}",
    )
    styles = getSampleStyleSheet()
    title_st = ParagraphStyle("RT", parent=styles["Heading3"], fontName=font_name, fontSize=10, alignment=1)
    meta_st = ParagraphStyle("RM", parent=styles["Normal"], fontName=font_name, fontSize=7.5, leading=10)

    story: list[Any] = [
        Paragraph(str(snapshot.get("outlet_name", "ICT BMC Café")), title_st),
    ]
    if snapshot.get("outlet_name_km"):
        story.append(Paragraph(str(snapshot["outlet_name_km"]), title_st))
    if is_reprint:
        story.append(Paragraph("<b>*** DUPLICATE REPRINT ***</b>", title_st))
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph(f"Receipt: <b>{receipt_no}</b>", meta_st))
    story.append(Paragraph(f"Trading Date: {snapshot.get('business_date', '')} · Channel: {snapshot.get('channel', '')}", meta_st))
    if snapshot.get("pickup_no"):
        story.append(Paragraph(f"Pickup Code: <b>{snapshot['pickup_no']}</b>", meta_st))
    story.append(Spacer(1, 2 * mm))

    cur = snapshot.get("currency", "USD")
    totals_data = [
        ["Subtotal", f"{cur} {snapshot.get('subtotal', '0.00')}"],
        ["Discount", f"- {cur} {snapshot.get('discount', '0.00')}"],
        ["Service", f"{cur} {snapshot.get('service', '0.00')}"],
        ["Tax", f"{cur} {snapshot.get('tax', '0.00')}"],
        ["Total Paid", f"{cur} {snapshot.get('total', '0.00')}"],
    ]
    t_tbl = Table(totals_data, colWidths=[38 * mm, 32 * mm])
    t_tbl.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), font_name),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("LINEABOVE", (0, 0), (-1, 0), 0.5, colors.black),
                ("LINEBELOW", (0, -1), (-1, -1), 0.8, colors.black),
            ]
        )
    )
    story.append(t_tbl)
    story.append(Spacer(1, 2 * mm))
    for t in snapshot.get("tenders", []):
        story.append(
            Paragraph(
                f"Tender: {str(t.get('method', '')).upper()} ({t.get('currency', cur)}) · Applied {t.get('applied')} · Change {t.get('change', '0.00')}",
                meta_st,
            )
        )
    doc.build(story)
    return buf.getvalue()
