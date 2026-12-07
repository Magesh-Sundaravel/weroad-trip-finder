from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from api import router
from catalog import load_catalog
from config import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Load the catalog once at startup."""
    app.state.catalog = load_catalog(get_settings().data_dir)
    yield


app = FastAPI(title="WeRoad trip finder", lifespan=lifespan)
app.include_router(router)
