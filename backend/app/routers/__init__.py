"""
路由模块导入
Router Module Imports
"""

from backend.app.routers.chat import router as chat_router
from backend.app.routers.emotion import router as emotion_router
from backend.app.routers.knowledge import router as knowledge_router
from backend.app.routers.websocket import router as websocket_router
from backend.app.routers.auth import router as auth_router

__all__ = [
    "chat_router",
    "emotion_router",
    "knowledge_router",
    "websocket_router",
    "auth_router"
]
