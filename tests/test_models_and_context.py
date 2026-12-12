import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from models import (
    Invoice,
    InvoiceData,
    InvoiceLookup,
    InvoiceStatus,
    WorkingHours,
    invoice_subject,
    validate_completed_month,
)
from tools.context import InvoiceContext
from tools.invoice_tools import _format_history_result


def sample_invoice_data(
    billing_period: str = "2026-11",
    hours: int = 73,
    rate: str = "25.00",
    invoice_number: str = "27",
) -> InvoiceData:
    return InvoiceData(
        invoice_number=invoice_number,
        invoice_date=date(2026, 12, 1),
        billing_period=billing_period,
        hours=hours,
        rate=Decimal(rate),
        client_name="Example Client LLC",
        client_address="123 Client Street, City, Country",
        client_vat="VAT-12345678",
        sender_name="Test Sender",
        sender_address="456 Sender Street, City, Country",
        sender_phone="+1-555-0100",
        bank_name="Test Bank",
        iban="TEST-IBAN-1234",
        remittance_purpose="Freelancer",
        remittance_code="0000",
    )


class TestModels(unittest.TestCase):
    def test_working_hours_rounding(self) -> None:
        base = dict(start_date=date(2026, 11, 1), end_date=date(2026, 11, 30))
        self.assertEqual(
            WorkingHours(**base, tracked_seconds=3600, billable_seconds=0).invoice_hours,
            0,
        )
        self.assertEqual(
            WorkingHours(**base, tracked_seconds=7200, billable_seconds=3600 + 1799).invoice_hours,
            1,
        )
        self.assertEqual(
            WorkingHours(**base, tracked_seconds=7200, billable_seconds=3600 + 1800).invoice_hours,
            2,
        )

    def test_invoice_data_total_and_subject(self) -> None:
        data = sample_invoice_data(billing_period="2026-11", hours=73, rate="25.50")
        self.assertEqual(data.total, Decimal("1861.50"))
        self.assertEqual(data.service_month, "November-2026")
        self.assertEqual(
            invoice_subject("2026-11"),
            "Invoice for Development Services - November-2026",
        )

    def test_validate_completed_month(self) -> None:
        validate_completed_month("2020-01")
        current = date.today().strftime("%Y-%m")
        with self.assertRaises(ValueError):
            validate_completed_month(current)
        with self.assertRaises(ValueError):
            validate_completed_month("2026-1")


class TestInvoiceContext(unittest.TestCase):
    def test_billing_period_rollover_january_and_leap_year(self) -> None:
        jan = InvoiceContext(today=date(2026, 1, 5))
        self.assertEqual(jan.start_date, date(2025, 12, 1))
        self.assertEqual(jan.end_date, date(2025, 12, 31))
        self.assertEqual(jan.billing_period, "2025-12")

        leap = InvoiceContext(today=date(2024, 3, 2))
        self.assertEqual(leap.start_date, date(2024, 2, 1))
        self.assertEqual(leap.end_date, date(2024, 2, 29))
        self.assertEqual(leap.billing_period, "2024-02")

    def test_result_states(self) -> None:
        data = sample_invoice_data()

        # Prepared draft
        ctx = InvoiceContext(draft=True, data=data, prepared=True)
        self.assertIn("saved in Gmail Drafts", ctx.result())

        # Preview mode
        preview_ctx = InvoiceContext(
            draft=False,
            data=data,
            pdf_path=Path("output/Invoice_preview_2026-11.pdf"),
        )
        self.assertIn("Preview saved", preview_ctx.result())

        # Blocked by Sent
        sent_invoice = Invoice(
            invoice_id=27,
            billing_period="2026-11",
            hours=73,
            status=InvoiceStatus.SENT,
        )
        sent_ctx = InvoiceContext(
            draft=True,
            history=InvoiceLookup(found=True, invoice=sent_invoice),
        )
        self.assertIn("No new invoice permitted", sent_ctx.result())

        # Blocked by Sending -> raises RuntimeError
        sending_invoice = sent_invoice.model_copy(update={"status": InvoiceStatus.SENDING})
        sending_ctx = InvoiceContext(
            draft=True,
            history=InvoiceLookup(found=True, invoice=sending_invoice),
        )
        with self.assertRaises(RuntimeError):
            sending_ctx.result()

        # Incomplete -> raises RuntimeError
        incomplete_ctx = InvoiceContext(draft=True)
        with self.assertRaises(RuntimeError):
            incomplete_ctx.result()

    def test_format_history_result_guides_model_on_draft(self) -> None:
        draft_invoice = Invoice(
            invoice_id=27,
            billing_period="2026-11",
            hours=73,
            status=InvoiceStatus.DRAFT,
        )
        draft_ctx = InvoiceContext(
            today=date(2026, 12, 12),
            history=InvoiceLookup(found=True, invoice=draft_invoice),
        )
        draft_msg = _format_history_result(draft_ctx)
        self.assertIn("Draft status", draft_msg)
        self.assertIn("Eligible to continue", draft_msg)

        empty_ctx = InvoiceContext(
            today=date(2026, 12, 12),
            history=InvoiceLookup(found=False, invoice=None),
        )
        self.assertIn("Eligible to continue", _format_history_result(empty_ctx))

        sent_ctx = InvoiceContext(
            today=date(2026, 12, 12),
            history=InvoiceLookup(
                found=True,
                invoice=draft_invoice.model_copy(update={"status": InvoiceStatus.SENT}),
            ),
        )
        self.assertIn("No new invoice permitted", _format_history_result(sent_ctx))


if __name__ == "__main__":
    unittest.main()
