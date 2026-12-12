from decimal import Decimal
from io import BytesIO
from pathlib import Path

from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import letter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from models import InvoiceData, validate_completed_month


FONT_DIR = Path(__file__).resolve().parents[1] / "assets" / "fonts"
INK = HexColor("#353535")
MUTED = HexColor("#747474")


def money(value: Decimal) -> str:
    return f"US${value:,.2f}"


def _draw_header(canvas: Canvas, data: InvoiceData) -> None:
    width, height = letter

    panel = HexColor("#F4F4F4")

    canvas.setTitle(f"Invoice {data.invoice_number}")
    canvas.setAuthor(data.sender_name)
    canvas.setFillColor(INK)

    canvas.setFont("InvoiceSans-Bold", 10.5)
    canvas.drawString(48, height - 34, data.sender_name)
    canvas.setFont("InvoiceSans", 10)
    address_lines = data.sender_address.rsplit(",", 1)
    canvas.drawString(48, height - 47, f"Address: {address_lines[0].strip()}")
    if len(address_lines) > 1:
        canvas.drawString(48, height - 59, address_lines[1].strip())

    canvas.setFont("InvoiceSans", 31)
    canvas.drawRightString(width - 48, height - 50, "INVOICE")
    canvas.setFillColor(MUTED)
    canvas.setFont("InvoiceSans", 12)
    canvas.drawRightString(width - 48, height - 69, f"# {data.invoice_number}")

    canvas.setFillColor(MUTED)
    canvas.setFont("InvoiceSans", 10)
    canvas.drawString(48, height - 125, "Bill To:")
    canvas.setFillColor(INK)
    canvas.setFont("InvoiceSans-Bold", 10)
    canvas.drawString(48, height - 141, f"Name: {data.client_name}")
    canvas.setFont("InvoiceSans", 10)
    client_lines = [line.strip() for line in data.client_address.split(",")]
    first_line = ", ".join(client_lines[:2]).strip()
    second_line = ", ".join(client_lines[2:]).strip()
    canvas.drawString(48, height - 154, f"Address: {first_line}")
    if second_line:
        canvas.drawString(48, height - 167, second_line)
        vat_y = height - 180
    else:
        vat_y = height - 167
    canvas.drawString(48, vat_y, f"VAT: {data.client_vat}")

    canvas.setFillColor(MUTED)
    canvas.drawString(440, height - 111, "Date:")
    canvas.setFillColor(INK)
    invoice_date = f"{data.invoice_date:%b} {data.invoice_date.day}, {data.invoice_date:%Y}"
    canvas.drawRightString(width - 48, height - 111, invoice_date)

    canvas.setFillColor(panel)
    canvas.roundRect(317, height - 152, 269, 26, 4, stroke=0, fill=1)
    canvas.setFillColor(INK)
    canvas.setFont("InvoiceSans-Bold", 11.5)
    canvas.drawString(392, height - 143, "Balance Due:")
    canvas.drawRightString(width - 48, height - 143, money(data.total))


def _draw_invoice_details(canvas: Canvas, data: InvoiceData) -> None:
    _, height = letter

    table = HexColor("#393939")

    table_y = height - 242
    canvas.setFillColor(table)
    canvas.roundRect(29, table_y, 554, 22, 4, stroke=0, fill=1)
    canvas.setFillColor(white)
    canvas.setFont("InvoiceSans", 9.5)
    canvas.drawString(44, table_y + 7, "Item")
    canvas.drawString(373, table_y + 7, "Quantity")
    canvas.drawRightString(493, table_y + 7, "Rate")
    canvas.drawRightString(567, table_y + 7, "Amount")

    row_y = table_y - 18
    canvas.setFillColor(INK)
    canvas.setFont("InvoiceSans-Bold", 9.5)
    canvas.drawString(44, row_y, f"Software development services {data.service_month}")
    canvas.setFont("InvoiceSans", 9.5)
    canvas.drawString(373, row_y, str(data.hours))
    canvas.drawRightString(493, row_y, money(data.rate))
    canvas.drawRightString(567, row_y, money(data.total))

    total_y = height - 325
    canvas.setFont("InvoiceSans", 9.5)
    canvas.setFillColor(MUTED)
    canvas.drawRightString(462, total_y, "Subtotal:")
    canvas.drawRightString(462, total_y - 22, "Tax (0%):")
    canvas.drawRightString(462, total_y - 44, "Total:")
    canvas.setFillColor(INK)
    canvas.drawRightString(567, total_y, money(data.total))
    canvas.drawRightString(567, total_y - 22, "US$0.00")
    canvas.drawRightString(567, total_y - 44, money(data.total))


def _draw_payment_details(canvas: Canvas, data: InvoiceData) -> None:
    _, height = letter

    notes_y = height - 421
    canvas.setFillColor(MUTED)
    canvas.drawString(48, notes_y, "Notes:")
    canvas.setFillColor(INK)
    notes = [
        ("Bank Name:", data.bank_name),
        ("IBAN:", data.iban),
        ("Remittance Purpose:", data.remittance_purpose),
        ("Remittance Code:", data.remittance_code),
    ]
    y = notes_y - 17
    for label, value in notes:
        canvas.drawString(48, y, label)
        canvas.drawString(48, y - 13, value)
        y -= 43


def generate_invoice_pdf(data: InvoiceData) -> bytes:
    validate_completed_month(data.billing_period)

    regular_font = FONT_DIR / "DejaVuSans.ttf"
    bold_font = FONT_DIR / "DejaVuSans-Bold.ttf"

    if regular_font.is_file() and bold_font.is_file():
        pdfmetrics.registerFont(TTFont("InvoiceSans", regular_font))
        pdfmetrics.registerFont(TTFont("InvoiceSans-Bold", bold_font))
    else:
        pdfmetrics.registerFont(pdfmetrics.Font("InvoiceSans", "Helvetica", "WinAnsiEncoding"))
        pdfmetrics.registerFont(pdfmetrics.Font("InvoiceSans-Bold", "Helvetica-Bold", "WinAnsiEncoding"))

    buffer = BytesIO()
    canvas = Canvas(buffer, pagesize=letter, pageCompression=1)

    _draw_header(canvas, data)
    _draw_invoice_details(canvas, data)
    _draw_payment_details(canvas, data)

    canvas.showPage()
    canvas.save()

    return buffer.getvalue()
