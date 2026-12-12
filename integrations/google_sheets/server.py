import os
from datetime import date
from pathlib import Path

import gspread
from dotenv import load_dotenv
from mcp.server import MCPServer

from models import Invoice, InvoiceLookup, InvoiceStatus, PreparedInvoices, validate_completed_month

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

EXPECTED_HEADERS = ["invoice_id", "billing_period", "hours", "status"]

mcp = MCPServer("Google Sheets")


def get_worksheet() -> gspread.Worksheet:
    client = gspread.service_account(
        filename=os.environ["GOOGLE_SERVICE_ACCOUNT_FILE"],
        scopes=os.environ["GOOGLE_SCOPES"].split(),
    )
    return client.open_by_key(
        os.environ["GOOGLE_SPREADSHEET_ID"]
    ).worksheet(os.environ["GOOGLE_WORKSHEET_NAME"])


def get_invoices(worksheet: gspread.Worksheet) -> dict[int, Invoice]:
    rows = worksheet.get("A1:D")
    if not rows or rows[0][:4] != EXPECTED_HEADERS:
        raise ValueError("Unexpected invoice sheet headers or column order.")

    invoices: dict[int, Invoice] = {}
    for row_num, values in enumerate(rows[1:], start=2):
        padded = [
            value if value != "" else None
            for value in (list(values[:4]) + [None] * 4)[:4]
        ]
        if all(value is None for value in padded):
            continue
        record = dict(zip(EXPECTED_HEADERS, padded, strict=True))
        invoices[row_num] = Invoice.model_validate(record)

    ids = {invoice.invoice_id for invoice in invoices.values()}
    periods = {invoice.billing_period for invoice in invoices.values()}
    if len(ids) != len(invoices) or len(periods) != len(invoices):
        raise ValueError("Duplicate invoice IDs or billing periods found.")

    return invoices


def find_invoice(invoices: dict[int, Invoice], billing_period: str) -> Invoice | None:
    return next(
        (invoice for invoice in invoices.values() if invoice.billing_period == billing_period),
        None,
    )


@mcp.tool(structured_output=True)
def get_invoice(billing_period: str) -> InvoiceLookup:
    """Check whether an invoice exists for a YYYY-MM billing period."""
    billing_date = date.fromisoformat(f"{billing_period}-01")
    if billing_date.strftime("%Y-%m") != billing_period:
        raise ValueError("Billing period must use YYYY-MM.")
    invoice = find_invoice(get_invoices(get_worksheet()), billing_period)
    return InvoiceLookup(found=invoice is not None, invoice=invoice)


@mcp.tool(structured_output=True)
def get_or_create_invoice(billing_period: str) -> Invoice:
    """Retrieve or reserve an invoice for a completed billing month."""
    validate_completed_month(billing_period)
    worksheet = get_worksheet()
    invoices = get_invoices(worksheet)
    invoice = find_invoice(invoices, billing_period)

    if invoice is not None:
        return invoice

    invoice = Invoice(
        invoice_id=max((item.invoice_id for item in invoices.values()), default=0) + 1,
        billing_period=billing_period,
        status=InvoiceStatus.DRAFT,
    )
    worksheet.append_row(
        [invoice.invoice_id, invoice.billing_period, "", invoice.status.value],
        value_input_option="RAW",
        table_range="A1:D",
    )
    return invoice


@mcp.tool(structured_output=True)
def list_prepared_invoices() -> PreparedInvoices:
    """List prepared invoices for reconciliation with Gmail Sent."""
    invoices = get_invoices(get_worksheet()).values()
    return PreparedInvoices(invoices=[
        invoice for invoice in invoices if invoice.status == InvoiceStatus.PREPARED
    ])


@mcp.tool(structured_output=True)
def update_invoice_status(
    invoice_id: int,
    billing_period: str,
    hours: int,
    status: InvoiceStatus,
) -> Invoice:
    """Record draft creation or a verified manually sent invoice."""
    validate_completed_month(billing_period)
    if hours <= 0:
        raise ValueError("Invoice hours must be positive.")

    worksheet = get_worksheet()
    invoices = get_invoices(worksheet)
    for row, invoice in invoices.items():
        if invoice.invoice_id != invoice_id or invoice.billing_period != billing_period:
            continue

        transition = (invoice.status, status)
        if transition not in (
            (InvoiceStatus.DRAFT, InvoiceStatus.SENDING),
            (InvoiceStatus.SENDING, InvoiceStatus.PREPARED),
            (InvoiceStatus.PREPARED, InvoiceStatus.SENT),
        ):
            raise ValueError("Invoice status transition is not allowed.")
        if invoice.hours is not None and invoice.hours != hours:
            raise ValueError("Saved invoice hours differ; review required.")

        worksheet.update(
            values=[[hours, status.value]],
            range_name=f"C{row}:D{row}",
            value_input_option="RAW",
        )
        return Invoice(
            invoice_id=invoice_id,
            billing_period=billing_period,
            hours=hours,
            status=status,
        )

    raise ValueError("Invoice not found.")


if __name__ == "__main__":
    mcp.run()
