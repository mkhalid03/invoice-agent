import asyncio
import logging
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from agents.mcp import MCPServerStdio

from models import InvoiceData, InvoiceLookup, InvoiceStatus, WorkingHours


logger = logging.getLogger(__name__)

SHEETS = "integrations.google_sheets.server"
HUBSTAFF = "integrations.hubstaff.server"


@dataclass
class InvoiceContext:
    draft: bool = False
    today: date = field(default_factory=date.today)

    history: InvoiceLookup | None = None
    hours: WorkingHours | None = None

    data: InvoiceData | None = None
    pdf_path: Path | None = None
    pdf_bytes: bytes | None = None

    prepared: bool = False
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    @property
    def end_date(self) -> date:
        return self.today.replace(day=1) - timedelta(days=1)

    @property
    def start_date(self) -> date:
        return self.end_date.replace(day=1)

    @property
    def billing_period(self) -> str:
        return self.start_date.strftime("%Y-%m")

    @property
    def blocked(self) -> str | None:
        if self.history is None:
            return None

        invoice = self.history.invoice

        if invoice is None or invoice.status == InvoiceStatus.DRAFT:
            return None

        return (
            f"Invoice #{invoice.invoice_id} is {invoice.status.value}. "
            "No new invoice permitted."
        )

    def result(self) -> str:
        # Report verified execution results instead of model-generated claims.
        if self.prepared:
            return (
                f"Invoice #{self.data.invoice_number} saved in Gmail Drafts. "
                "Status: Prepared. No client email sent."
            )

        blocked = self.blocked

        if blocked:
            invoice = self.history.invoice

            if invoice.status in (
                InvoiceStatus.SENDING,
                InvoiceStatus.FAILED,
            ):
                raise RuntimeError(f"{blocked} Manual review required.")

            return blocked

        if not self.draft and self.pdf_path and self.data:
            return (
                f"Preview saved: {self.pdf_path}. "
                f"Hours: {self.data.hours}. "
                f"Total: US${self.data.total}. "
                "No email sent."
            )

        raise RuntimeError(
            "Agent stopped before completing the requested task. "
            "Inspect the trace; no success reported."
        )


async def call_mcp(
    module: str,
    tool: str,
    arguments: dict,
) -> dict:
    logger.info("MCP call %s.%s %s", module, tool, arguments)

    params = {
        "command": sys.executable,
        "args": ["-m", module],
    }

    async with MCPServerStdio(
        name=module,
        params=params,
        client_session_timeout_seconds=120,
    ) as server:
        result = await server.call_tool(tool, arguments)

        if result.is_error:
            raise RuntimeError(
                f"MCP tool {tool} failed: {result.content}"
            )

        if result.structured_content is None:
            raise RuntimeError(
                f"MCP tool {tool} returned no structured data."
            )

        response = result.structured_content

        logger.info("MCP result %s: %s", tool, response)

        return response
