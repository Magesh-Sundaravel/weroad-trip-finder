from datetime import date

from fastapi import Request

from catalog import Catalog
from config import get_settings


def get_catalog(request: Request) -> Catalog:
    """Return the catalog the app loaded at startup."""
    return request.app.state.catalog


def get_today() -> date:
    """Return Demo today from settings."""
    return get_settings().demo_today
