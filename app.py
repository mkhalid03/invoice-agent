import argparse
import asyncio
import fcntl
import logging
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

from agent import run_agent
from diagnostics import configure_logging
from integrations.gmail.client import GmailClient
from models import InvoiceLookup, InvoiceStatus, PreparedInvoices
from tools.context import SHEETS, InvoiceContext, call_mcp
from tools.email_tools import update_status


async def reconcile_sent_invoices() -> None:
    raw = await call_mcp(SHEETS, "list_prepared_invoices", {})
    prepared = PreparedInvoices.model_validate(raw).invoices

    if not prepared:
        return

    missing_drafts: list[int] = []

    with GmailClient() as gmail:
        for invoice in prepared:
            if invoice.hours is None:
                logging.warning(
                    "Invoice #%s has no saved hours; review required.",
                    invoice.invoice_id,
                )
                continue

            if gmail.find_invoice(invoice, "SENT"):
                await update_status(
                    invoice,
                    invoice.hours,
                    InvoiceStatus.SENT,
                )

                logging.info(
                    "Invoice #%s found in Gmail Sent.",
                    invoice.invoice_id,
                )
            elif not gmail.find_invoice(invoice, "DRAFT"):
                missing_drafts.append(invoice.invoice_id)

    if missing_drafts:
        ids = ", ".join(f"#{invoice_id}" for invoice_id in missing_drafts)
        raise RuntimeError(
            f"Prepared invoice {ids} missing from Gmail Drafts and Sent. "
            "Review required."
        )


async def run_scheduled(debug: bool) -> str:
    await reconcile_sent_invoices()

    today = date.today()
    period = InvoiceContext(today=today).billing_period

    raw = await call_mcp(
        SHEETS,
        "get_invoice",
        {"billing_period": period},
    )

    history = InvoiceLookup.model_validate(raw)
    invoice = history.invoice

    if history.found != (invoice is not None):
        raise ValueError("Inconsistent invoice lookup response.")

    if invoice is None:
        return await run_agent(draft=True, debug=debug, today=today)

    if invoice.billing_period != period:
        raise ValueError("Unexpected invoice billing period.")

    if invoice.status in (InvoiceStatus.SENDING, InvoiceStatus.FAILED):
        raise RuntimeError(
            f"Invoice #{invoice.invoice_id} requires manual review."
        )

    if invoice.status != InvoiceStatus.DRAFT:
        return (
            f"Invoice #{invoice.invoice_id}: {invoice.status.value}. "
            "No new draft needed."
        )

    return await run_agent(draft=True, debug=debug, today=today)


def main() -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()

    mode.add_argument(
        "--draft",
        "--send",
        dest="draft",
        action="store_true",
        help="Create a Gmail draft and notify yourself.",
    )

    mode.add_argument(
        "--scheduled",
        action="store_true",
        help="Check pending invoices and prepare a draft if needed.",
    )

    parser.add_argument(
        "--debug",
        action="store_true",
        help="Include model and tool payloads in local traces.",
    )

    args = parser.parse_args()
    lock_path = Path(__file__).with_name(".invoice-agent.lock")

    with lock_path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("InvoiceAgent is already running.")
            return 1

        log_path = configure_logging(args.debug)

        try:
            load_dotenv()

            if args.scheduled:
                result = asyncio.run(run_scheduled(args.debug))
            else:
                result = asyncio.run(
                    run_agent(draft=args.draft, debug=args.debug)
                )

            print(result)

            return 0

        except Exception:
            logging.exception(
                "InvoiceAgent failed. Inspect the log before retrying: %s",
                log_path,
            )

            return 1


if __name__ == "__main__":
    raise SystemExit(main())
