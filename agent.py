import logging
import os
from datetime import date
from urllib.parse import urlparse

from agents import Agent, ModelSettings, OpenAIChatCompletionsModel, RunConfig, Runner
from dotenv import load_dotenv
from openai import AsyncOpenAI

from tools.context import InvoiceContext
from tools.email_tools import create_invoice_draft
from tools.invoice_tools import check_invoice_history, generate_invoice, get_working_hours

logger = logging.getLogger(__name__)

INSTRUCTIONS = """You are InvoiceAgent, an invoice preparation agent.
Check invoice history before preparing the previous month's invoice.
If check_invoice_history says preparation is blocked, stop.
If no invoice exists or the existing invoice has Draft status, continue preparation.
Retrieve verified hours and generate the invoice PDF using the tools.
In draft mode, create the Gmail draft and notify the owner. In preview mode, only generate the PDF.
Use tool results as facts. Never invent values or claim an action succeeded without a tool result.
Stop when the task is complete or a blocking error occurs."""


def get_model_name() -> str:
    # Keep compatibility with existing environment configurations.
    model_name = (
        os.getenv("OPENAI_MODEL")
        or os.getenv("OPENAI_MODEL_NAME")
        or os.getenv("OLLAMA_MODEL")
        or os.getenv("MODEL_NAME")
        or os.getenv("MODEL")
    )
    if not model_name:
        raise ValueError("Set OPENAI_MODEL to your installed Ollama model name.")

    return model_name


def create_agent(model: OpenAIChatCompletionsModel, draft: bool) -> Agent:
    tools = [check_invoice_history, get_working_hours, generate_invoice]
    if draft:
        tools.append(create_invoice_draft)

    return Agent(
        name="InvoiceAgent",
        instructions=INSTRUCTIONS,
        model=model,
        model_settings=ModelSettings(
            temperature=0,
            parallel_tool_calls=False,
        ),
        tools=tools,
    )


async def run_agent(
    draft: bool = False,
    debug: bool = False,
    today: date | None = None,
) -> str:
    load_dotenv()

    base_url = os.getenv("OPENAI_BASE_URL", "http://localhost:11434/v1")
    if urlparse(base_url).hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("OPENAI_BASE_URL must point to local Ollama.")

    model_name = get_model_name()
    state = InvoiceContext(draft=draft, today=today or date.today())
    action = "Prepare a Gmail draft for" if draft else "Preview"
    task = f"{action} my invoice for {state.billing_period}."

    logger.info(
        "Agent started: model=%s, period=%s, draft=%s",
        model_name,
        state.billing_period,
        draft,
    )

    async with AsyncOpenAI(
        base_url=base_url,
        api_key=os.getenv("OPENAI_API_KEY") or "ollama",
        timeout=120,
        max_retries=0,
    ) as client:
        model = OpenAIChatCompletionsModel(
            model=model_name,
            openai_client=client,
        )
        agent = create_agent(model, draft)

        result = await Runner.run(
            agent,
            task,
            context=state,
            max_turns=12,
            run_config=RunConfig(
                trace_include_sensitive_data=debug,
                tracing_disabled=False,
            ),
        )

    logger.debug("Agent response (unverified): %s", result.final_output)

    return state.result()
