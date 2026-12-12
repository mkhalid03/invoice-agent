import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr
from html import escape

from models import InvoiceData, invoice_subject, validate_completed_month


def build_invoice_email(data: InvoiceData, pdf_bytes: bytes) -> EmailMessage:
    validate_completed_month(data.billing_period)

    from_name = os.getenv("SMTP_FROM_NAME", data.sender_name)
    from_email = os.environ["SMTP_FROM_EMAIL"]
    recipient = os.environ["INVOICE_CLIENT_EMAIL"]

    message = EmailMessage()
    message["From"] = formataddr((from_name, from_email))
    message["To"] = recipient
    message["Subject"] = invoice_subject(data.billing_period)
    message.set_content(_build_body(data, from_name))
    message.add_alternative(_build_html_body(data, from_name), subtype="html")
    message.add_attachment(
        pdf_bytes,
        maintype="application",
        subtype="pdf",
        filename=f"Invoice_{data.invoice_number}.pdf",
    )

    return message


def build_review_notification(data: InvoiceData) -> EmailMessage:
    message = EmailMessage()
    message["From"] = os.environ["SMTP_FROM_EMAIL"]
    recipient = os.environ["INVOICE_REVIEW_EMAIL"].strip()
    if recipient.casefold() == os.environ["INVOICE_CLIENT_EMAIL"].strip().casefold():
        raise ValueError("Review and client email addresses must be different.")
    message["To"] = recipient
    message["Subject"] = f"InvoiceAgent: Invoice #{data.invoice_number} ready for review"
    message.set_content(
        f"Invoice #{data.invoice_number} for {data.service_month} is ready in Gmail Drafts.\n\n"
        f"Working hours: {data.hours}\n"
        f"Total: US${data.total:,.2f}\n\n"
        "Open Gmail Drafts to review the email and PDF, then press Send when ready.\n"
        "https://mail.google.com/mail/u/0/#drafts\n\n"
        "No invoice email has been sent to the client."
    )
    return message


def send_review_notification(message: EmailMessage) -> None:
    recipient = os.environ["INVOICE_REVIEW_EMAIL"].strip()
    if recipient.casefold() == os.environ["INVOICE_CLIENT_EMAIL"].strip().casefold():
        raise ValueError("Review and client email addresses must be different.")
    _validate_recipient(message, recipient)

    host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    port = int(os.getenv("SMTP_PORT", "587"))
    use_ssl = os.getenv("SMTP_USE_SSL", "false").lower() in {"1", "true", "yes"}
    username = os.environ["SMTP_USERNAME"]
    password = os.environ["SMTP_PASSWORD"]
    context = ssl.create_default_context()

    if use_ssl:
        server = smtplib.SMTP_SSL(host, port, context=context, timeout=30)
    else:
        server = smtplib.SMTP(host, port, timeout=30)

    with server:
        if not use_ssl:
            server.starttls(context=context)

        server.login(username, password)
        server.send_message(message, to_addrs=[recipient])


def _validate_recipient(message: EmailMessage, recipient: str) -> None:
    addresses = message["To"].addresses if message["To"] else ()
    if len(addresses) != 1 or addresses[0].addr_spec.casefold() != recipient.strip().casefold():
        raise ValueError("Only the configured review recipient is allowed.")

    if message.get_all("Cc") or message.get_all("Bcc"):
        raise ValueError("Additional email recipients are not allowed.")


def _build_body(data: InvoiceData, from_name: str) -> str:
    recipient_name = os.environ["INVOICE_CLIENT_CONTACT"]

    return f"""{recipient_name},

I hope this message finds you well.

Attached is the invoice for {data.hours} hours of development services provided during the billing period. The details of the work performed are outlined in the invoice.

Invoice Summary:

- Project: Software Development Services
- Hours Worked: {data.hours} hours

Payment Details:

- Bank Name: {data.bank_name}
- IBAN: {data.iban}
- Remittance Purpose: {data.remittance_purpose}
- Remittance Code: {data.remittance_code}

Please review the attached invoice at your earliest convenience. If you have any questions or require further information, feel free to reach out to me.

Thank you for your business; I look forward to your prompt payment.

Best regards,

{from_name}
Web Developer
{data.sender_phone}"""


def _build_html_body(data: InvoiceData, from_name: str) -> str:
    recipient_name = os.environ["INVOICE_CLIENT_CONTACT"]
    phone_link = data.sender_phone.replace("-", "").replace(" ", "")

    return f"""<!doctype html>
<html>
<body style="margin:0;padding:0;background:#ffffff;color:#222222;font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.6;">
  <div style="max-width:680px;margin:0;padding:8px 0;">
    <p style="margin:0 0 18px;">{escape(recipient_name)},</p>
    <p style="margin:0 0 18px;">I hope this message finds you well.</p>
    <p style="margin:0 0 18px;">Attached is the invoice for <strong>{data.hours} hours</strong> of development services provided during the billing period. The details of the work performed are outlined in the invoice.</p>

    <p style="margin:24px 0 8px;"><strong>Invoice Summary:</strong></p>
    <ul style="margin:0 0 18px;padding-left:24px;">
      <li style="margin:4px 0;"><strong>Project:</strong> Software Development Services</li>
      <li style="margin:4px 0;"><strong>Hours Worked:</strong> {data.hours} hours</li>
    </ul>

    <p style="margin:24px 0 8px;"><strong>Payment Details:</strong></p>
    <ul style="margin:0 0 18px;padding-left:24px;">
      <li style="margin:4px 0;"><strong>Bank Name:</strong> {escape(data.bank_name)}</li>
      <li style="margin:4px 0;"><strong>IBAN:</strong> {escape(data.iban)}</li>
      <li style="margin:4px 0;"><strong>Remittance Purpose:</strong> {escape(data.remittance_purpose)}</li>
      <li style="margin:4px 0;"><strong>Remittance Code:</strong> {escape(data.remittance_code)}</li>
    </ul>

    <p style="margin:0 0 18px;">Please review the attached invoice at your earliest convenience. If you have any questions or require further information, feel free to reach out to me.</p>
    <p style="margin:0 0 18px;">Thank you for your business; I look forward to your prompt payment.</p>
    <p style="margin:28px 0 0;">Best regards,</p>
    <p style="margin:28px 0 0;">{escape(from_name)}<br>Web Developer<br><a href="tel:{escape(phone_link)}" style="color:#1155cc;text-decoration:underline;">{escape(data.sender_phone)}</a></p>
  </div>
</body>
</html>"""
