import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from app import reconcile_sent_invoices
from models import Invoice, InvoiceStatus


class TestReconcileSentInvoices(unittest.IsolatedAsyncioTestCase):
    def _prepared_payload(self, *invoices: Invoice) -> dict:
        return {"invoices": [inv.model_dump(mode="json") for inv in invoices]}

    async def test_marks_sent_when_found_in_gmail_sent(self) -> None:
        invoice = Invoice(
            invoice_id=27,
            billing_period="2026-11",
            hours=73,
            status=InvoiceStatus.PREPARED,
        )
        gmail = MagicMock()
        gmail.__enter__.return_value = gmail
        gmail.find_invoice.side_effect = lambda inv, label: label == "SENT"

        with (
            patch("app.call_mcp", new=AsyncMock(return_value=self._prepared_payload(invoice))),
            patch("app.GmailClient", return_value=gmail),
            patch("app.update_status", new=AsyncMock()) as mock_update,
        ):
            await reconcile_sent_invoices()

        mock_update.assert_awaited_once_with(invoice, 73, InvoiceStatus.SENT)

    async def test_stays_prepared_when_draft_still_exists(self) -> None:
        invoice = Invoice(
            invoice_id=27,
            billing_period="2026-11",
            hours=73,
            status=InvoiceStatus.PREPARED,
        )
        gmail = MagicMock()
        gmail.__enter__.return_value = gmail
        gmail.find_invoice.side_effect = lambda inv, label: label == "DRAFT"

        with (
            patch("app.call_mcp", new=AsyncMock(return_value=self._prepared_payload(invoice))),
            patch("app.GmailClient", return_value=gmail),
            patch("app.update_status", new=AsyncMock()) as mock_update,
        ):
            await reconcile_sent_invoices()

        mock_update.assert_not_awaited()

    async def test_raises_when_prepared_invoice_missing_from_drafts_and_sent(self) -> None:
        invoice = Invoice(
            invoice_id=27,
            billing_period="2026-11",
            hours=73,
            status=InvoiceStatus.PREPARED,
        )
        gmail = MagicMock()
        gmail.__enter__.return_value = gmail
        gmail.find_invoice.return_value = False

        with (
            patch("app.call_mcp", new=AsyncMock(return_value=self._prepared_payload(invoice))),
            patch("app.GmailClient", return_value=gmail),
            patch("app.update_status", new=AsyncMock()) as mock_update,
        ):
            with self.assertRaisesRegex(RuntimeError, r"#27.*missing from Gmail Drafts and Sent"):
                await reconcile_sent_invoices()

        mock_update.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
