from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from agent import build_agent, build_client
from api import router
from catalog import load_catalog
from config import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Load the catalog, render the prompt and tools, and build the client once."""
    settings = get_settings()
    app.state.catalog = load_catalog(settings.data_dir)
    app.state.agent = build_agent(app.state.catalog, settings)
    app.state.llm_client = build_client(settings)
    yield


app = FastAPI(title="WeRoad trip finder", lifespan=lifespan)
app.include_router(router)
