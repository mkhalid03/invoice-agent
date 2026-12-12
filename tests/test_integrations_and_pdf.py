import os
import unittest
from datetime import date
from unittest.mock import MagicMock, patch

from integrations.google_sheets.server import get_invoices
from integrations.hubstaff.client import HubstaffClient
from models import InvoiceStatus
from services.invoice_service import generate_invoice_pdf
from tests.test_models_and_context import sample_invoice_data


class TestIntegrationsAndPdf(unittest.TestCase):
    def test_generate_invoice_pdf(self) -> None:
        data = sample_invoice_data(billing_period="2026-11")
        pdf = generate_invoice_pdf(data)
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertGreater(len(pdf), 1000)

    def test_generate_invoice_pdf_rejects_current_month(self) -> None:
        current = date.today().strftime("%Y-%m")
        data = sample_invoice_data(billing_period=current)
        with self.assertRaises(ValueError):
            generate_invoice_pdf(data)

    def test_google_sheets_get_invoices_handles_extra_columns_and_blanks(self) -> None:
        worksheet = MagicMock()
        worksheet.get.return_value = [
            ["invoice_id", "billing_period", "hours", "status", "extra_notes"],
            ["27", "2026-11", "73", "Sent", "paid on time"],
            ["", "", "", ""],
            ["28", "2026-12", "", "Draft"],
        ]

        invoices = get_invoices(worksheet)
        self.assertEqual(set(invoices.keys()), {2, 4})
        self.assertEqual(invoices[2].invoice_id, 27)
        self.assertEqual(invoices[2].hours, 73)
        self.assertEqual(invoices[2].status, InvoiceStatus.SENT)
        self.assertEqual(invoices[4].invoice_id, 28)
        self.assertIsNone(invoices[4].hours)
        self.assertEqual(invoices[4].status, InvoiceStatus.DRAFT)

    def test_google_sheets_rejects_bad_headers_and_duplicates(self) -> None:
        bad_headers = MagicMock()
        bad_headers.get.return_value = [["id", "period", "hours", "status"]]
        with self.assertRaises(ValueError):
            get_invoices(bad_headers)

        duplicate_ids = MagicMock()
        duplicate_ids.get.return_value = [
            ["invoice_id", "billing_period", "hours", "status"],
            ["27", "2026-10", "70", "Sent"],
            ["27", "2026-11", "73", "Sent"],
        ]
        with self.assertRaises(ValueError):
            get_invoices(duplicate_ids)

    def test_hubstaff_client_requires_https_urls(self) -> None:
        bad_env = {
            "HUBSTAFF_AUTH_URL": "http://account.hubstaff.com/access_tokens",
            "HUBSTAFF_API_URL": "https://api.hubstaff.com/v2",
        }
        with patch.dict(os.environ, bad_env, clear=False):
            with self.assertRaises(ValueError):
                HubstaffClient()


if __name__ == "__main__":
    unittest.main()
