"""
情绪感知型自适应学习伴侣系统 - 主入口
Emotion-Aware Adaptive Learning Companion System - Main Entry
"""

import os
import sys
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend.app.config import settings
from backend.app.routers import (
    chat_router,
    emotion_router,
    knowledge_router,
    websocket_router
)
from backend.app.services import (
    expression_analyzer,
    voice_emotion_analyzer,
    rag_engine,
    llm_service,
    session_manager
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    
    print("=" * 60)
    print("  情绪感知型自适应学习伴侣系统启动中...")
    print(f"  版本: {settings.APP_VERSION}")
    print("=" * 60)
    
    print("\n[初始化] 正在初始化服务组件...")
    
    print("  [1/5] 表情分析器...")
    try:
        expression_analyzer.initialize()
        print("      ✓ 表情分析器初始化成功")
    except ImportError as e:
        print(f"      ⚠ 表情分析器初始化失败: {e}")
        print("        请安装: pip install opencv-python mediapipe numpy")
    
    print("  [2/5] 语音情绪分析器...")
    try:
        voice_emotion_analyzer.initialize()
        print("      ✓ 语音情绪分析器初始化成功")
    except ImportError as e:
        print(f"      ⚠ 语音情绪分析器初始化失败: {e}")
        print("        请安装: pip install librosa numpy")
    
    print("  [3/5] RAG知识库引擎...")
    try:
        rag_engine.initialize()
        stats = rag_engine.get_stats()
        print(f"      ✓ RAG引擎初始化成功 (文档: {stats.get('document_count', 'N/A')})")
    except ImportError as e:
        print(f"      ⚠ RAG引擎初始化失败: {e}")
        print("        请安装: pip install langchain chromadb langchain-openai")
    
    print("  [4/5] LLM大语言模型服务...")
    try:
        llm_service.initialize()
        print(f"      ✓ LLM服务初始化成功 (模型: {settings.LLM_MODEL})")
    except Exception as e:
        print(f"      ⚠ LLM服务初始化失败: {e}")
        print("        请配置 OPENAI_API_KEY 环境变量")
    
    print("  [5/5] 会话管理器...")
    await session_manager.start_cleanup_task()
    print("      ✓ 会话管理器启动成功")
    
    print("\n[就绪] 所有服务组件初始化完成")
    print(f"[信息] API端点: http://{settings.HOST}:{settings.PORT}")
    print(f"[信息] 调试页面: http://{settings.HOST}:{settings.PORT}/ws/debug")
    print(f"[信息] API文档: http://{settings.HOST}:{settings.PORT}/docs")
    print("=" * 60)
    
    yield
    
    print("\n[关闭] 正在停止系统...")
    print("[关闭] 系统已停止")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="""
    情绪感知型自适应学习伴侣系统
    
    核心功能:
    - 🎭 实时表情识别与专注度分析
    - 🎙️ 语音情绪识别
    - 🧠 RAG智能知识库检索
    - 🤖 大语言模型个性化教学
    - 🌐 WebSocket实时通信
    """,
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat_router)
app.include_router(emotion_router)
app.include_router(knowledge_router)
app.include_router(websocket_router)


@app.get("/")
async def root():
    """根路径 - 系统信息"""
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "status": "running",
        "endpoints": {
            "docs": "/docs",
            "chat": "/api/chat",
            "emotion": "/api/emotion",
            "knowledge": "/api/knowledge",
            "websocket": "/ws"
        }
    }


@app.get("/health")
async def health_check():
    """健康检查"""
    from backend.app.services import expression_analyzer, voice_emotion_analyzer, rag_engine, llm_service
    
    services = {
        "expression_analyzer": expression_analyzer._initialized,
        "voice_emotion_analyzer": voice_emotion_analyzer._initialized,
        "rag_engine": rag_engine._initialized,
        "llm_service": llm_service._initialized
    }
    
    all_ok = all(services.values())
    
    return {
        "status": "healthy" if all_ok else "degraded",
        "services": services,
        "timestamp": __import__("datetime").datetime.now().isoformat()
    }


@app.get("/api/config")
async def get_config():
    """获取公共配置（不含敏感信息）"""
    return {
        "app_name": settings.APP_NAME,
        "app_version": settings.APP_VERSION,
        "llm_model": settings.LLM_MODEL,
        "emotion_history_window": settings.EMOTION_HISTORY_WINDOW,
        "focus_threshold": settings.FOCUS_THRESHOLD,
        "confusion_threshold": settings.CONFUSION_THRESHOLD
    }


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """全局异常处理器"""
    import traceback
    from datetime import datetime
    
    error_id = datetime.now().strftime("%Y%m%d%H%M%S")
    
    if settings.DEBUG:
        detail = {
            "error_id": error_id,
            "message": str(exc),
            "type": type(exc).__name__,
            "traceback": traceback.format_exc()
        }
    else:
        detail = {
            "error_id": error_id,
            "message": "服务器内部错误"
        }
    
    return JSONResponse(
        status_code=500,
        content=detail
    )


def run_server():
    """运行服务器"""
    uvicorn.run(
        "backend.app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.DEBUG,
        log_level="info"
    )


if __name__ == "__main__":
    run_server()
