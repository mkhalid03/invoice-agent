import os
from pathlib import Path

from agents import RunContextWrapper, function_tool

from models import (
    Invoice,
    InvoiceData,
    InvoiceLookup,
    InvoiceStatus,
    WorkingHours,
)
from services.invoice_service import generate_invoice_pdf
from tools.context import HUBSTAFF, SHEETS, InvoiceContext, call_mcp


OUTPUT = Path(__file__).resolve().parents[1] / "output"


def _format_history_result(state: InvoiceContext) -> str:
    if state.blocked:
        return state.blocked

    invoice = state.history.invoice
    if invoice is None:
        return (
            f"No existing invoice for {state.billing_period}. "
            "Eligible to continue; call get_working_hours next."
        )

    return (
        f"Invoice #{invoice.invoice_id} for {state.billing_period} is in Draft status. "
        "Eligible to continue; call get_working_hours next."
    )


@function_tool(failure_error_function=None)
async def check_invoice_history(
    ctx: RunContextWrapper[InvoiceContext],
) -> str:
    """Check invoice history before preparing the previous month's invoice."""

    state = ctx.context

    async with state.lock:
        if state.history is not None:
            return _format_history_result(state)

        response = await call_mcp(
            SHEETS,
            "get_invoice",
            {"billing_period": state.billing_period},
        )

        history = InvoiceLookup.model_validate(response)
        invoice = history.invoice

        if history.found != (invoice is not None):
            raise ValueError("Inconsistent invoice lookup response.")

        if invoice and invoice.billing_period != state.billing_period:
            raise ValueError("Unexpected invoice billing period.")

        state.history = history

        return _format_history_result(state)


@function_tool(failure_error_function=None)
async def get_working_hours(
    ctx: RunContextWrapper[InvoiceContext],
) -> str:
    """Retrieve verified billable hours for the previous month."""

    state = ctx.context

    async with state.lock:
        if state.history is None:
            return "Call check_invoice_history first."

        if state.blocked:
            return state.blocked

        if state.hours is not None:
            return state.hours.model_dump_json()

        arguments = {
            "organization_id": int(os.environ["HUBSTAFF_ORGANIZATION_ID"]),
            "start_date": state.start_date.isoformat(),
            "end_date": state.end_date.isoformat(),
        }

        response = await call_mcp(
            HUBSTAFF,
            "get_working_hours",
            arguments,
        )

        hours = WorkingHours.model_validate(response)

        if (
            hours.start_date != state.start_date
            or hours.end_date != state.end_date
        ):
            raise ValueError("Hubstaff returned an unexpected billing period.")

        if hours.billable_seconds > hours.tracked_seconds:
            raise ValueError("Hubstaff billable time exceeds tracked time.")

        if hours.invoice_hours <= 0:
            raise ValueError("No positive invoice hours found. Review required.")

        check_saved_hours(state.history.invoice, hours.invoice_hours)

        state.hours = hours

        return hours.model_dump_json()


def check_saved_hours(invoice: Invoice | None, hours: int) -> None:
    if invoice is None or invoice.hours is None:
        return

    if invoice.hours != hours:
        raise ValueError(
            "Saved invoice hours differ from Hubstaff. Review required."
        )


def build_invoice(
    state: InvoiceContext,
    invoice_number: str,
) -> InvoiceData:
    return InvoiceData(
        invoice_number=invoice_number,
        invoice_date=state.today,
        billing_period=state.billing_period,
        hours=state.hours.invoice_hours,
        rate=os.environ["INVOICE_HOURLY_RATE"],
        client_name=os.environ["INVOICE_CLIENT_NAME"],
        client_address=os.environ["INVOICE_CLIENT_ADDRESS"],
        client_vat=os.environ["INVOICE_CLIENT_VAT"],
        sender_name=os.environ["INVOICE_SENDER_NAME"],
        sender_address=os.environ["INVOICE_SENDER_ADDRESS"],
        sender_phone=os.environ["INVOICE_SENDER_PHONE"],
        bank_name=os.environ["INVOICE_BANK_NAME"],
        iban=os.environ["INVOICE_IBAN"],
        remittance_purpose=os.environ["INVOICE_REMITTANCE_PURPOSE"],
        remittance_code=os.environ["INVOICE_REMITTANCE_CODE"],
    )


async def reserve_invoice(
    state: InvoiceContext,
    existing_invoice: Invoice | None,
    hours: int,
) -> Invoice:
    required_settings = (
        "INVOICE_CLIENT_CONTACT",
        "INVOICE_CLIENT_EMAIL",
        "INVOICE_REVIEW_EMAIL",
        "SMTP_FROM_EMAIL",
        "SMTP_USERNAME",
        "SMTP_PASSWORD",
    )

    for key in required_settings:
        if not os.getenv(key):
            raise ValueError(f"Missing configuration: {key}")

    response = await call_mcp(
        SHEETS,
        "get_or_create_invoice",
        {"billing_period": state.billing_period},
    )

    invoice = Invoice.model_validate(response)

    if (
        invoice.billing_period != state.billing_period
        or invoice.status != InvoiceStatus.DRAFT
    ):
        raise RuntimeError("Reserved invoice is not an eligible draft.")

    if existing_invoice and invoice.invoice_id != existing_invoice.invoice_id:
        raise RuntimeError("Invoice ID changed since history lookup.")

    check_saved_hours(invoice, hours)

    return invoice


@function_tool(failure_error_function=None)
async def generate_invoice(
    ctx: RunContextWrapper[InvoiceContext],
) -> str:
    """Generate a PDF using verified hours. Reserve an invoice ID in draft mode."""

    state = ctx.context

    async with state.lock:
        if state.prepared:
            return "Already prepared in Gmail Drafts."

        if state.blocked:
            return state.blocked

        if state.hours is None or state.history is None:
            return "Check invoice history and retrieve working hours first."

        if state.pdf_path:
            return f"PDF already generated: {state.pdf_path.name}."

        invoice = state.history.invoice
        invoice_number = str(invoice.invoice_id) if invoice else "PREVIEW"

        data = build_invoice(state, invoice_number)

        if state.draft:
            reserved = await reserve_invoice(
                state,
                invoice,
                data.hours,
            )

            state.history = InvoiceLookup(
                found=True,
                invoice=reserved,
            )

            data = data.model_copy(
                update={"invoice_number": str(reserved.invoice_id)},
            )

        pdf = generate_invoice_pdf(data)

        OUTPUT.mkdir(mode=0o700, exist_ok=True)
        OUTPUT.chmod(0o700)

        if state.draft:
            filename = f"Invoice_{data.invoice_number}.pdf"
        else:
            filename = f"Invoice_preview_{state.billing_period}.pdf"

        path = OUTPUT / filename
        path.write_bytes(pdf)
        path.chmod(0o600)

        state.data = data
        state.pdf_bytes = pdf
        state.pdf_path = path

        return (
            f"PDF saved: {filename}. "
            f"Verified hours: {data.hours}. "
            f"Total: US${data.total}."
        )
