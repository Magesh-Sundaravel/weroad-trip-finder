import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from agent import build_agent, build_client
from api import router
from config import get_settings
from guard import CostGuard
from observability.tracing import build_langfuse
from store import open_store

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Build the catalog, agent, clients and guard once; flush Langfuse on exit."""
    settings = get_settings()
    with open_store(settings) as store:
        app.state.catalog = store.catalog
        app.state.text_matcher = store.text_matcher
        app.state.agent = build_agent(store.catalog, settings, store.text_matcher)
        app.state.llm_client = build_client(settings)
        app.state.guard = CostGuard(settings)
        app.state.langfuse = build_langfuse(settings)
        yield
        if app.state.langfuse is not None:
            try:
                await asyncio.to_thread(app.state.langfuse.shutdown)
            except Exception:  # a failed flush must not fail the shutdown
                logger.warning("Langfuse failed to flush on shutdown", exc_info=True)


app = FastAPI(title="WeRoad trip finder", lifespan=lifespan)
app.include_router(router)


@app.get("/health")
def health() -> dict[str, str]:
    """Return 200 once the lifespan has run (catalog loaded)."""
    return {"status": "ok"}
