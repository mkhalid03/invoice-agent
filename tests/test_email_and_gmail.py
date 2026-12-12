import os
import unittest
from email.message import EmailMessage
from unittest.mock import patch

from integrations.gmail.client import message_matches
from models import invoice_subject
from services.email_service import (
    _validate_recipient,
    build_invoice_email,
    build_review_notification,
)
from tests.test_models_and_context import sample_invoice_data


class TestEmailAndGmail(unittest.TestCase):
    def setUp(self) -> None:
        self.env = {
            "SMTP_FROM_NAME": "Test <Sender>",
            "SMTP_FROM_EMAIL": "sender@example.com",
            "INVOICE_CLIENT_EMAIL": "client@example.com",
            "INVOICE_CLIENT_CONTACT": "Alex & Co",
            "INVOICE_REVIEW_EMAIL": "Review@Example.com",
        }

    def test_build_invoice_email_and_gmail_matching(self) -> None:
        data = sample_invoice_data(billing_period="2026-11", invoice_number="27")
        pdf_bytes = b"%PDF-1.4 fake"

        with patch.dict(os.environ, self.env, clear=False):
            msg = build_invoice_email(data, pdf_bytes)

        expected_subject = invoice_subject("2026-11")
        self.assertEqual(msg["Subject"], expected_subject)

        html_part = msg.get_body(preferencelist=("html",))
        self.assertIsNotNone(html_part)
        html_content = html_part.get_content()
        self.assertIn("Alex &amp; Co", html_content)
        self.assertIn("Test &lt;Sender&gt;", html_content)

        # Matches expected recipient (case-insensitive) and PDF attachment
        self.assertTrue(
            message_matches(msg, expected_subject, "CLIENT@example.com", "Invoice_27.pdf")
        )
        self.assertFalse(
            message_matches(msg, expected_subject, "other@example.com", "Invoice_27.pdf")
        )
        self.assertFalse(
            message_matches(msg, expected_subject, "client@example.com", "Invoice_28.pdf")
        )
        self.assertFalse(
            message_matches(msg, "Wrong Subject", "client@example.com", "Invoice_27.pdf")
        )

    def test_review_notification_rejects_client_email(self) -> None:
        data = sample_invoice_data()
        bad_env = {**self.env, "INVOICE_REVIEW_EMAIL": "  CLIENT@example.com "}
        with patch.dict(os.environ, bad_env, clear=False):
            with self.assertRaises(ValueError):
                build_review_notification(data)

    def test_validate_recipient_case_insensitive_and_strict(self) -> None:
        msg = EmailMessage()
        msg["To"] = "review@example.com"
        _validate_recipient(msg, " Review@Example.com ")

        msg_cc = EmailMessage()
        msg_cc["To"] = "review@example.com"
        msg_cc["Cc"] = "extra@example.com"
        with self.assertRaises(ValueError):
            _validate_recipient(msg_cc, "review@example.com")

        msg_wrong = EmailMessage()
        msg_wrong["To"] = "client@example.com"
        with self.assertRaises(ValueError):
            _validate_recipient(msg_wrong, "review@example.com")


if __name__ == "__main__":
    unittest.main()
