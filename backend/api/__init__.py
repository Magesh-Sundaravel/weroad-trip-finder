from fastapi import APIRouter

from api.chat import router as chat_router
from api.search import router as search_router

router = APIRouter()
router.include_router(search_router)
router.include_router(chat_router)

__all__ = ["router"]
