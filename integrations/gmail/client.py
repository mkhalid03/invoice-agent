import imaplib
import logging
import os
import ssl
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser

from models import Invoice, invoice_subject

logger = logging.getLogger(__name__)

DRAFTS = '"[Gmail]/Drafts"'
SENT = '"[Gmail]/Sent Mail"'
MAILBOXES = {"DRAFT": DRAFTS, "SENT": SENT}


def check_response(operation: str, status: str, response: list) -> None:
    if status != "OK":
        raise RuntimeError(f"Gmail {operation} failed: {status} {response}")


class GmailClient:
    def __enter__(self) -> "GmailClient":
        username = os.environ["SMTP_USERNAME"]
        password = os.environ["SMTP_PASSWORD"]
        if username.casefold() != os.environ["SMTP_FROM_EMAIL"].casefold():
            raise ValueError("SMTP_USERNAME must match SMTP_FROM_EMAIL for Gmail drafts.")

        self.client = imaplib.IMAP4_SSL(
            "imap.gmail.com",
            ssl_context=ssl.create_default_context(),
            timeout=30,
        )
        try:
            self.client.login(username, password)
        except Exception:
            self.client.shutdown()
            raise

        return self

    def __exit__(self, *exc) -> None:
        self.client.__exit__(*exc)

    def create_draft(self, message: EmailMessage) -> None:
        status, response = self.client.append(
            DRAFTS,
            r"\Draft",
            None,
            message.as_bytes(policy=policy.SMTP),
        )
        check_response("draft creation", status, response)
        logger.info("Gmail draft created.")

    def find_invoice(self, invoice: Invoice, label: str) -> bool:
        mailbox = MAILBOXES[label]
        subject = invoice_subject(invoice.billing_period)
        recipient = os.environ["INVOICE_CLIENT_EMAIL"]
        filename = f"Invoice_{invoice.invoice_id}.pdf"

        status, response = self.client.select(mailbox, readonly=True)
        check_response("mailbox selection", status, response)

        escaped_subject = subject.replace("\\", "\\\\").replace('"', '\\"')
        status, response = self.client.uid("SEARCH", None, "SUBJECT", f'"{escaped_subject}"')
        check_response("invoice search", status, response)

        if not response or not response[0]:
            return False

        for uid in response[0].split():
            message = self.get_message(uid)
            if message_matches(message, subject, recipient, filename):
                return True

        return False

    def get_message(self, uid: bytes) -> EmailMessage:
        status, response = self.client.uid("FETCH", uid, "(BODY.PEEK[])")
        check_response("message retrieval", status, response)

        for part in response:
            if isinstance(part, tuple):
                return BytesParser(policy=policy.default).parsebytes(part[1])

        raise RuntimeError(f"Gmail returned no message content for UID {uid!r}.")


def message_matches(message: EmailMessage, subject: str, recipient: str, filename: str) -> bool:
    if message["Subject"] != subject:
        return False

    addresses = message["To"].addresses if message["To"] else ()
    if len(addresses) != 1 or addresses[0].addr_spec.casefold() != recipient.casefold():
        return False

    return any(
        part.get_filename() == filename and part.get_content_type() == "application/pdf"
        for part in message.iter_attachments()
    )
