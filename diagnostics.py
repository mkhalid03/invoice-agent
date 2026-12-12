import json
import logging
from datetime import datetime
from pathlib import Path

from agents.tracing import TracingProcessor, set_trace_processors

logger = logging.getLogger(__name__)


class LocalTraceProcessor(TracingProcessor):
    """Record SDK traces locally instead of exporting them to OpenAI."""

    def on_trace_start(self, trace):
        logger.info("Trace started: %s", trace.trace_id)

    def on_trace_end(self, trace):
        logger.info("Trace ended: %s", trace.trace_id)

    def on_span_start(self, span):
        logger.debug("Span started: %s %s", span.span_id, span.span_data.type)

    def on_span_end(self, span):
        logger.info("Span completed: %s", json.dumps(span.export(), default=str))

    def shutdown(self):
        pass

    def force_flush(self):
        pass


def configure_logging(debug: bool) -> Path:
    directory = Path(__file__).resolve().parent / "logs"
    directory.mkdir(mode=0o700, exist_ok=True)
    directory.chmod(0o700)

    path = directory / f"invoice-agent-{datetime.now():%Y%m%d}.log"
    path.touch(mode=0o600, exist_ok=True)
    path.chmod(0o600)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(path, encoding="utf-8"),
        ],
    )

    if debug:
        logger.setLevel(logging.DEBUG)
        logging.getLogger("agent").setLevel(logging.DEBUG)

    # Keep HTTP-level logs quiet to avoid exposing credentials.
    for name in ("httpx", "httpcore", "openai", "mcp"):
        logging.getLogger(name).setLevel(logging.WARNING)

    set_trace_processors([LocalTraceProcessor()])

    return path
