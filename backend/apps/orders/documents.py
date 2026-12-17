"""Printable documents built from order snapshots (never from live catalog data).

These are commercial documents, not certified fiscal invoices.
"""

import io
import os

import arabic_reshaper
from bidi.algorithm import get_display
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.common.geo import GOVERNORATES
from apps.common.money import format_tnd

FONT_CANDIDATES = [
    os.environ.get("STOCKLINK_PDF_FONT", ""),
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
]
FONT_NAME = "StockLinkSans"
_registered = None

GOV_LABEL = {c: fr for c, fr, _ in GOVERNORATES}
NAVY = colors.HexColor("#102A43")


def font_name():
    global _registered
    if _registered:
        return _registered
    for path in FONT_CANDIDATES:
        if path and os.path.exists(path):
            pdfmetrics.registerFont(TTFont(FONT_NAME, path))
            _registered = FONT_NAME
            return _registered
    raise RuntimeError("No Arabic-capable TTF font found; set STOCKLINK_PDF_FONT")


def has_arabic(text):
    return any("\u0600" <= ch <= "\u06ff" for ch in text or "")


def shape(text):
    """Arabic letters must be reshaped and reordered for left-to-right PDF drawing."""
    if not text:
        return ""
    if has_arabic(text):
        return get_display(arabic_reshaper.reshape(text))
    return text


def esc(text):
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


UNIT_LABELS = {"UNIT": "unité", "PACK": "pack", "CARTON": "carton", "BAG": "sac", "CRATE": "casier"}


def build(order, kind):
    """kind: 'purchase_order' (with prices) or 'delivery_note' (quantities only)."""
    fn = font_name()
    styles = {
        "title": ParagraphStyle("t", fontName=fn, fontSize=16, leading=20, textColor=NAVY),
        "body": ParagraphStyle("b", fontName=fn, fontSize=9, leading=12),
        "small": ParagraphStyle(
            "s", fontName=fn, fontSize=7.5, leading=10, textColor=colors.HexColor("#486581")
        ),
    }
    buf = io.BytesIO()

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(fn, 7.5)
        canvas.drawString(15 * mm, 10 * mm, f"StockLink — {order.reference} — document commercial non fiscal")
        canvas.drawRightString(195 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=18 * mm,
        title=f"{order.reference}",
        author="StockLink",
    )
    title = "Bon de commande" if kind == "purchase_order" else "Bon de livraison"
    local = timezone.localtime(order.submitted_at)
    story = [
        Paragraph(f"{title} — {esc(order.reference)}", styles["title"]),
        Paragraph(f"Date de commande : {local:%d/%m/%Y %H:%M} (Africa/Tunis)", styles["body"]),
        Spacer(1, 4 * mm),
    ]
    if order.method == "DELIVERY":
        dest = f"{esc(shape(order.recipient_name))} — {esc(order.recipient_phone)}<br/>{esc(shape(order.ship_line))}, {esc(shape(order.ship_city))}, {GOV_LABEL.get(order.ship_governorate, order.ship_governorate)}"
        mode = "Livraison"
    else:
        dest = f"Retrait : {esc(shape(order.pickup_address))}"
        mode = "Retrait"
    parties = Table(
        [
            [
                Paragraph(f"<b>Vendeur</b><br/>{esc(shape(order.seller_name))}", styles["body"]),
                Paragraph(f"<b>Acheteur</b><br/>{esc(shape(order.buyer_name))}", styles["body"]),
                Paragraph(f"<b>{mode}</b><br/>{dest}", styles["body"]),
            ]
        ],
        colWidths=[60 * mm, 60 * mm, 60 * mm],
    )
    parties.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.grey),
                ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.lightgrey),
            ]
        )
    )
    story += [parties, Spacer(1, 5 * mm)]
    if kind == "purchase_order":
        header = ["SKU", "Désignation", "Unité", "Qté", "Prix du lot", "Montant"]
        widths = [25 * mm, 70 * mm, 22 * mm, 13 * mm, 25 * mm, 25 * mm]
    else:
        header = ["SKU", "Désignation", "Unité", "Qté", "Pièces", "Contrôle"]
        widths = [25 * mm, 78 * mm, 22 * mm, 15 * mm, 20 * mm, 20 * mm]
    rows = [header]
    for item in order.items.all():
        name = esc(item.product_name_fr)
        if item.variant:
            name += f" — {esc(item.variant)}"
        if item.product_name_ar:
            name += f"<br/>{esc(shape(item.product_name_ar))}"
        unit = f"{UNIT_LABELS.get(item.sale_unit, item.sale_unit)} de {item.pieces_per_unit}"
        if kind == "purchase_order":
            rows.append(
                [
                    item.sku,
                    Paragraph(name, styles["body"]),
                    unit,
                    str(item.qty),
                    format_tnd(item.unit_price_millimes),
                    format_tnd(item.line_total_millimes),
                ]
            )
        else:
            rows.append(
                [
                    item.sku,
                    Paragraph(name, styles["body"]),
                    unit,
                    str(item.qty),
                    str(item.qty * item.pieces_per_unit),
                    "☐",
                ]
            )
    table = Table(rows, colWidths=widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), fn),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("ALIGN", (3, 1), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F6F8FA")]),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.lightgrey),
            ]
        )
    )
    story.append(table)
    story.append(Spacer(1, 4 * mm))
    if kind == "purchase_order":
        totals = Table(
            [
                ["Marchandises", format_tnd(order.subtotal_millimes)],
                *(
                    [[f"Remise ({order.promo_code})", "-" + format_tnd(order.discount_millimes)]]
                    if order.discount_millimes
                    else []
                ),
                [
                    "Frais de livraison" if order.method == "DELIVERY" else "Retrait",
                    format_tnd(order.fee_millimes),
                ],
                ["Total", format_tnd(order.total_millimes)],
            ],
            colWidths=[40 * mm, 35 * mm],
            hAlign="RIGHT",
        )
        totals.setStyle(
            TableStyle(
                [
                    ("FONTNAME", (0, 0), (-1, -1), fn),
                    ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                    ("LINEABOVE", (0, 2), (-1, 2), 0.75, NAVY),
                    ("FONTSIZE", (0, 2), (-1, 2), 10),
                ]
            )
        )
        story.append(totals)
        story.append(Spacer(1, 3 * mm))
        story.append(
            Paragraph(
                "Paiement à la livraison ou au retrait, directement au vendeur. "
                "Montants annoncés par le vendeur ; aucun taux fiscal n'est appliqué par StockLink.",
                styles["small"],
            )
        )
    else:
        story.append(Paragraph("Signature et date de réception : ________________________", styles["body"]))
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph("Ce document n'est pas une facture fiscale certifiée.", styles["small"]))
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
