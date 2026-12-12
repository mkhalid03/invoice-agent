from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from enum import StrEnum

from pydantic import BaseModel, Field, computed_field


class Organization(BaseModel):
    id: int
    name: str


class WorkingHours(BaseModel):
    start_date: date
    end_date: date
    tracked_seconds: int = Field(ge=0)
    billable_seconds: int = Field(ge=0)

    @computed_field
    @property
    def invoice_hours(self) -> int:
        return (self.billable_seconds + 1800) // 3600


class InvoiceStatus(StrEnum):
    DRAFT = "Draft"
    SENDING = "Sending"
    PREPARED = "Prepared"
    SENT = "Sent"
    PAID = "Paid"
    FAILED = "Failed"


class Invoice(BaseModel):
    invoice_id: int = Field(gt=0)
    billing_period: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    hours: int | None = Field(default=None, ge=0)
    status: InvoiceStatus


class InvoiceLookup(BaseModel):
    found: bool
    invoice: Invoice | None


class PreparedInvoices(BaseModel):
    invoices: list[Invoice]


class InvoiceData(BaseModel):
    invoice_number: str
    invoice_date: date
    billing_period: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    hours: int = Field(gt=0)
    rate: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    client_name: str = Field(min_length=1)
    client_address: str = Field(min_length=1)
    client_vat: str = Field(min_length=1)
    sender_name: str = Field(min_length=1)
    sender_address: str = Field(min_length=1)
    sender_phone: str = Field(min_length=1)
    bank_name: str = Field(min_length=1)
    iban: str = Field(min_length=1)
    remittance_purpose: str = Field(min_length=1)
    remittance_code: str = Field(min_length=1)

    @property
    def service_month(self) -> str:
        return format_service_month(self.billing_period)

    @computed_field
    @property
    def total(self) -> Decimal:
        return (self.hours * self.rate).quantize(Decimal("0.01"), ROUND_HALF_UP)


def format_service_month(billing_period: str) -> str:
    return date.fromisoformat(f"{billing_period}-01").strftime("%B-%Y")


def invoice_subject(billing_period: str) -> str:
    return f"Invoice for Development Services - {format_service_month(billing_period)}"


def validate_completed_month(billing_period: str) -> None:
    billing_date = date.fromisoformat(f"{billing_period}-01")

    if billing_date.strftime("%Y-%m") != billing_period:
        raise ValueError("Billing period must use YYYY-MM.")

    if billing_date >= date.today().replace(day=1):
        raise ValueError("Invoices can only be created for completed billing months.")
