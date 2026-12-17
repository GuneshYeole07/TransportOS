"""PDF generation for Lorry Receipts and GST freight invoices (ReportLab), each with a QR verification code."""
import io
from decimal import Decimal
import qrcode
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from app.core.config import get_settings
from app.services.fmt import inr, dmy

NAVY = colors.HexColor("#1e3a5f")
GREY = colors.HexColor("#5b6472")
LINE = colors.HexColor("#c9cfd8")


def _qr(url: str) -> ImageReader:
    img = qrcode.make(url, box_size=4, border=1)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return ImageReader(buf)


def verify_url(token: str) -> str:
    return f"{get_settings().public_base_url}/verify/{token}"


def _header(c, company, title, number, token):
    w, h = A4
    c.setFillColor(NAVY)
    c.rect(0, h - 28 * mm, w, 28 * mm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(15 * mm, h - 12 * mm, company.name)
    c.setFont("Helvetica", 8.5)
    c.drawString(15 * mm, h - 17 * mm, (company.address or "")[:110])
    c.drawString(15 * mm, h - 21.5 * mm, f"GSTIN: {company.gstin or '-'}   PAN: {company.pan or '-'}   Ph: {company.phone or '-'}")
    c.setFont("Helvetica-Bold", 13)
    c.drawRightString(w - 15 * mm, h - 12 * mm, title)
    c.setFont("Helvetica", 9)
    c.drawRightString(w - 15 * mm, h - 17.5 * mm, number)
    c.drawImage(_qr(verify_url(token)), w - 40 * mm, h - 62 * mm, 25 * mm, 25 * mm)
    c.setFillColor(GREY)
    c.setFont("Helvetica", 6.5)
    c.drawCentredString(w - 27.5 * mm, h - 65 * mm, "Scan to verify authenticity")
    c.setFillColor(colors.black)


def _kv(c, x, y, label, value, width=80 * mm):
    c.setFont("Helvetica", 7.5)
    c.setFillColor(GREY)
    c.drawString(x, y, label.upper())
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(x, y - 4.5 * mm, str(value if value not in (None, "") else "-")[:60])


def _box(c, x, y, w, h):
    c.setStrokeColor(LINE)
    c.rect(x, y, w, h, fill=0, stroke=1)


def lorry_receipt_pdf(company, trip, order, customer, lr_no, token, copy_label="CONSIGNOR COPY") -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    _header(c, company, "LORRY RECEIPT", f"LR No. {lr_no}", token)
    y = h - 38 * mm
    c.setFont("Helvetica-Bold", 8)
    c.setFillColor(NAVY)
    c.drawString(15 * mm, y, copy_label)
    c.setFillColor(colors.black)
    y -= 8 * mm
    _kv(c, 15 * mm, y, "LR Date", dmy(trip.dispatched_at or trip.planned_start))
    _kv(c, 60 * mm, y, "Trip No.", trip.trip_no)
    _kv(c, 105 * mm, y, "Vehicle No.", trip.vehicle.registration_no if trip.vehicle else "-")
    y -= 14 * mm
    _kv(c, 15 * mm, y, "From", trip.origin)
    _kv(c, 60 * mm, y, "To", trip.destination)
    _kv(c, 105 * mm, y, "Driver", trip.driver.full_name if trip.driver else "-")
    y -= 16 * mm
    _box(c, 15 * mm, y - 26 * mm, 88 * mm, 30 * mm)
    _box(c, 107 * mm, y - 26 * mm, 88 * mm, 30 * mm)
    _kv(c, 18 * mm, y - 2 * mm, "Consignor", order.consignor_name or customer.name)
    c.setFont("Helvetica", 8)
    c.drawString(18 * mm, y - 12 * mm, order.pickup_address[:58])
    c.drawString(18 * mm, y - 17 * mm, order.pickup_city)
    _kv(c, 110 * mm, y - 2 * mm, "Consignee", order.consignee_name or "-")
    c.setFont("Helvetica", 8)
    c.drawString(110 * mm, y - 12 * mm, order.delivery_address[:58])
    c.drawString(110 * mm, y - 17 * mm, order.delivery_city)
    y -= 38 * mm
    # goods table
    cols = [(15, "Description of goods"), (100, "Packages"), (125, "Actual wt (kg)"), (155, "Charged wt (kg)")]
    c.setFillColor(colors.HexColor("#eef2f7"))
    c.rect(15 * mm, y - 2 * mm, 180 * mm, 7 * mm, fill=1, stroke=0)
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 8)
    for x, t in cols:
        c.drawString((x + 2) * mm, y, t)
    y -= 8 * mm
    c.setFont("Helvetica", 9)
    c.drawString(17 * mm, y, order.goods_description[:60])
    c.drawString(102 * mm, y, str(order.packages or "-"))
    c.drawString(127 * mm, y, f"{trip.loaded_weight_kg or order.weight_kg:,.0f}")
    c.drawString(157 * mm, y, f"{order.weight_kg:,.0f}")
    y -= 14 * mm
    _kv(c, 15 * mm, y, "Customer PO / Ref", order.customer_ref)
    _kv(c, 75 * mm, y, "Freight", "TO BE BILLED (TBB)")
    _kv(c, 135 * mm, y, "GST payable by", "Consignor (RCM)" if customer.reverse_charge else "Transporter")
    y -= 22 * mm
    c.setFont("Helvetica", 7.5)
    c.setFillColor(GREY)
    c.drawString(15 * mm, y, "Goods carried at owner's risk. Subject to terms of carriage under the Carriage by Road Act, 2007.")
    c.setFillColor(colors.black)
    y -= 26 * mm
    c.line(15 * mm, y, 70 * mm, y)
    c.line(140 * mm, y, 195 * mm, y)
    c.setFont("Helvetica", 8)
    c.drawString(15 * mm, y - 4 * mm, "Consignor signature")
    c.drawString(140 * mm, y - 4 * mm, f"For {company.name[:30]}")
    c.setFont("Helvetica", 6.5)
    c.setFillColor(GREY)
    c.drawString(15 * mm, 10 * mm, f"System-generated by TransportOS. Verification ID {token[:10]}…")
    c.showPage()
    c.save()
    return buf.getvalue()


def invoice_pdf(company, invoice, customer, items, token) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    _header(c, company, "TAX INVOICE", f"No. {invoice.invoice_no}", token)
    y = h - 40 * mm
    _kv(c, 15 * mm, y, "Invoice date", dmy(invoice.invoice_date))
    _kv(c, 55 * mm, y, "Due date", dmy(invoice.due_date))
    _kv(c, 95 * mm, y, "Place of supply", invoice.place_of_supply)
    _kv(c, 130 * mm, y, "SAC", invoice.sac_code)
    y -= 16 * mm
    _box(c, 15 * mm, y - 22 * mm, 140 * mm, 26 * mm)
    _kv(c, 18 * mm, y - 2 * mm, "Bill to", customer.name)
    c.setFont("Helvetica", 8)
    c.drawString(18 * mm, y - 12 * mm, (customer.billing_address or "")[:90])
    c.drawString(18 * mm, y - 17 * mm, f"GSTIN: {customer.gstin or 'Unregistered'}")
    y -= 32 * mm
    cols = [(15, "#"), (22, "Description"), (100, "LR No."), (128, "Vehicle"), (160, "Amount (INR)")]
    c.setFillColor(colors.HexColor("#eef2f7"))
    c.rect(15 * mm, y - 2 * mm, 180 * mm, 7 * mm, fill=1, stroke=0)
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 8)
    for x, t in cols:
        c.drawString((x + 1) * mm, y, t)
    c.setFont("Helvetica", 8.5)
    for i, it in enumerate(items, 1):
        y -= 7 * mm
        c.drawString(16 * mm, y, str(i))
        c.drawString(23 * mm, y, it.description[:44])
        c.drawString(101 * mm, y, it.lr_number or "-")
        c.drawString(129 * mm, y, it.vehicle_no or "-")
        c.drawRightString(193 * mm, y, inr(it.amount, symbol=False))
        if y < 70 * mm:
            c.showPage()
            y = h - 20 * mm
    y -= 6 * mm
    c.setStrokeColor(LINE)
    c.line(110 * mm, y, 195 * mm, y)
    rows = [("Taxable value", invoice.subtotal)]
    if invoice.reverse_charge:
        rows.append((f"GST {invoice.gst_rate}% payable by recipient (RCM)", Decimal("0")))
    elif invoice.igst_amount:
        rows.append((f"IGST @ {invoice.gst_rate}%", invoice.igst_amount))
    else:
        rows += [(f"CGST @ {invoice.gst_rate / 2}%", invoice.cgst_amount), (f"SGST @ {invoice.gst_rate / 2}%", invoice.sgst_amount)]
    rows.append(("Invoice total", invoice.total_amount))
    for label, val in rows:
        y -= 6 * mm
        bold = label == "Invoice total"
        c.setFont("Helvetica-Bold" if bold else "Helvetica", 9 if bold else 8.5)
        c.drawString(112 * mm, y, label)
        c.drawRightString(193 * mm, y, inr(val))
    y -= 14 * mm
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(15 * mm, y, "Payment details")
    c.setFont("Helvetica", 8.5)
    c.drawString(15 * mm, y - 5 * mm, f"{company.bank_name or ''}  A/c {company.bank_account or '-'}  IFSC {company.bank_ifsc or '-'}")
    c.drawString(15 * mm, y - 10 * mm, f"UPI: {company.upi_id or '-'}   Please quote invoice number {invoice.invoice_no} as reference.")
    c.setFont("Helvetica", 6.5)
    c.setFillColor(GREY)
    c.drawString(15 * mm, 10 * mm, "Supporting LR / POD copies are available on the secure invoice portal link. System-generated invoice.")
    c.showPage()
    c.save()
    return buf.getvalue()
