from fastapi import APIRouter

from .approvals import router as approvals_router
from .chat import router as chat_router
from .conversations import router as conversations_router
from .debug import router as debug_router
from .extensions import router as extensions_router
from .health import router as health_router

v1_router = APIRouter()
v1_router.include_router(health_router)
v1_router.include_router(conversations_router)
v1_router.include_router(chat_router)
v1_router.include_router(approvals_router)
v1_router.include_router(extensions_router)
v1_router.include_router(debug_router)
