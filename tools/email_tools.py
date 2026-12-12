import asyncio
import logging

from agents import RunContextWrapper, function_tool

from integrations.gmail.client import GmailClient
from models import Invoice, InvoiceLookup, InvoiceStatus
from services.email_service import (
    build_invoice_email,
    build_review_notification,
    send_review_notification,
)
from tools.context import SHEETS, InvoiceContext, call_mcp


logger = logging.getLogger(__name__)


async def update_status(
    invoice: Invoice,
    hours: int,
    status: InvoiceStatus,
) -> Invoice:
    arguments = {
        "invoice_id": invoice.invoice_id,
        "billing_period": invoice.billing_period,
        "hours": hours,
        "status": status.value,
    }

    response = await call_mcp(
        SHEETS,
        "update_invoice_status",
        arguments,
    )

    updated_invoice = Invoice.model_validate(response)

    expected_invoice = invoice.model_copy(
        update={"hours": hours, "status": status},
    )

    if updated_invoice != expected_invoice:
        raise ValueError("Unexpected invoice status update response.")

    return updated_invoice


@function_tool(failure_error_function=None)
async def create_invoice_draft(
    ctx: RunContextWrapper[InvoiceContext],
) -> str:
    """Create a verified Gmail draft and notify the owner. Never send to the client."""

    state = ctx.context

    async with state.lock:
        if not state.draft:
            return "Preview mode: Gmail draft creation is not authorized."

        if state.prepared:
            return "Already prepared in Gmail Drafts."

        if state.blocked:
            return state.blocked

        if (
            state.data is None
            or state.pdf_bytes is None
            or state.history is None
            or state.history.invoice is None
        ):
            return "Generate the verified invoice PDF first."

        invoice = state.history.invoice
        data = state.data

        message = build_invoice_email(data, state.pdf_bytes)
        notification = build_review_notification(data)

        with GmailClient() as gmail:
            if (
                gmail.find_invoice(invoice, "SENT")
                or gmail.find_invoice(invoice, "DRAFT")
            ):
                raise RuntimeError(
                    "An invoice email already exists in Gmail. "
                    "Review before retrying."
                )

            # Protect against interrupted draft creation.
            invoice = await update_status(
                invoice,
                data.hours,
                InvoiceStatus.SENDING,
            )

            state.history = InvoiceLookup(
                found=True,
                invoice=invoice,
            )

            gmail.create_draft(message)

        invoice = await update_status(
            invoice,
            data.hours,
            InvoiceStatus.PREPARED,
        )

        state.history = InvoiceLookup(
            found=True,
            invoice=invoice,
        )

        state.prepared = True

        # Notification failure must not cause duplicate draft creation,
        # but retry once and surface a clear error so the draft is not missed.
        last_error: Exception | None = None
        for attempt in range(2):
            try:
                send_review_notification(notification)
                last_error = None
                break
            except Exception as exc:
                last_error = exc
                if attempt == 0:
                    logger.warning(
                        "Review notification attempt 1 failed for invoice #%s; retrying.",
                        invoice.invoice_id,
                    )
                    await asyncio.sleep(2)

        if last_error is not None:
            raise RuntimeError(
                f"Invoice #{invoice.invoice_id} draft was created and marked Prepared, "
                "but the review notification email failed. Check Gmail Drafts manually."
            ) from last_error

        logger.info(
            "Review notification sent for invoice #%s.",
            invoice.invoice_id,
        )

        return (
            "Gmail draft created and review notification sent. "
            "Status: Prepared."
        )
