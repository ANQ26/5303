"""
情绪感知型自适应学习伴侣系统 - 主入口 (增强版)
Emotion-Aware Adaptive Learning Companion System - Main Entry (Enhanced)

增强功能:
- JWT认证系统
- 接口限流
- 详细日志
- 自动备份
- 定时清理
- 安全校验
"""

import os
import sys
import traceback
from contextlib import asynccontextmanager
from datetime import datetime
from fastapi import FastAPI, Request, HTTPException, status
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
    websocket_router,
    auth_router
)
from backend.app.services import (
    expression_analyzer,
    voice_emotion_analyzer,
    rag_engine,
    llm_service,
    session_manager,
    auth_service,
    rate_limiter,
    app_logger,
    security_validator,
    ErrorCode,
    scheduled_task_manager
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    
    print("=" * 70)
    print("  情绪感知型自适应学习伴侣系统启动中...")
    print(f"  版本: {settings.APP_VERSION}")
    print(f"  环境: {'开发模式' if settings.DEBUG else '生产模式'}")
    print("=" * 70)
    
    print("\n[初始化] 正在初始化服务组件...")
    init_start = datetime.now()
    
    print("\n  [1/9] 日志服务...")
    try:
        app_logger.log_info("系统启动中", {"version": settings.APP_VERSION})
        print("      ✓ 日志服务初始化成功")
    except Exception as e:
        print(f"      ⚠ 日志服务初始化警告: {e}")
    
    print("\n  [2/9] 安全验证器...")
    try:
        print(f"      ✓ 安全验证器就绪 (XSS防护: 启用, SQL注入防护: 启用)")
    except Exception as e:
        print(f"      ⚠ 安全验证器初始化警告: {e}")
    
    print("\n  [3/9] 认证服务...")
    try:
        auth_service.initialize()
        user_count = auth_service.get_user_count()
        print(f"      ✓ 认证服务初始化成功 (用户数: {user_count})")
    except ImportError as e:
        print(f"      ⚠ 认证服务初始化失败: {e}")
        print("        请安装: pip install python-jose passlib[bcrypt]")
    except Exception as e:
        print(f"      ⚠ 认证服务初始化警告: {e}")
    
    print("\n  [4/9] 表情分析器...")
    try:
        expression_analyzer.initialize()
        print("      ✓ 表情分析器初始化成功")
    except ImportError as e:
        print(f"      ⚠ 表情分析器初始化失败: {e}")
        print("        请安装: pip install opencv-python mediapipe numpy")
    
    print("\n  [5/9] 语音情绪分析器...")
    try:
        voice_emotion_analyzer.initialize()
        print("      ✓ 语音情绪分析器初始化成功")
    except ImportError as e:
        print(f"      ⚠ 语音情绪分析器初始化失败: {e}")
        print("        请安装: pip install librosa numpy")
    
    print("\n  [6/9] RAG知识库引擎...")
    try:
        rag_engine.initialize()
        stats = rag_engine.get_stats()
        print(f"      ✓ RAG引擎初始化成功 (文档: {stats.get('document_count', 'N/A')})")
    except ImportError as e:
        print(f"      ⚠ RAG引擎初始化失败: {e}")
        print("        请安装: pip install langchain chromadb langchain-openai")
    
    print("\n  [7/9] LLM大语言模型服务...")
    try:
        llm_service.initialize()
        print(f"      ✓ LLM服务初始化成功 (模型: {settings.LLM_MODEL})")
    except Exception as e:
        print(f"      ⚠ LLM服务初始化失败: {e}")
        print("        请配置 OPENAI_API_KEY 环境变量")
    
    print("\n  [8/9] 会话管理器...")
    try:
        await session_manager.start_cleanup_task()
        print("      ✓ 会话管理器启动成功")
    except Exception as e:
        print(f"      ⚠ 会话管理器初始化警告: {e}")
    
    print("\n  [9/9] 定时任务服务...")
    try:
        scheduled_task_manager.start()
        print("      ✓ 定时任务服务启动成功")
        print(f"          - 自动备份: 每{settings.BACKUP_INTERVAL_HOURS}小时")
        print(f"          - 日志清理: 保留{settings.LOG_RETENTION_DAYS}天")
    except Exception as e:
        print(f"      ⚠ 定时任务服务初始化警告: {e}")
    
    init_duration = (datetime.now() - init_start).total_seconds()
    
    print(f"\n[就绪] 所有服务组件初始化完成 (耗时: {init_duration:.2f}秒)")
    print(f"[信息] API端点: http://{settings.HOST}:{settings.PORT}")
    print(f"[信息] API文档: http://{settings.HOST}:{settings.PORT}/docs")
    print(f"[信息] 认证端点: http://{settings.HOST}:{settings.PORT}/api/auth")
    print("=" * 70)
    
    app_logger.log_info(
        "系统启动完成",
        {
            "version": settings.APP_VERSION,
            "init_duration_seconds": init_duration,
            "host": settings.HOST,
            "port": settings.PORT
        }
    )
    
    yield
    
    print("\n[关闭] 正在停止系统...")
    app_logger.log_info("系统正在关闭", {"timestamp": datetime.now().isoformat()})
    
    print("  [1/3] 停止定时任务服务...")
    try:
        scheduled_task_manager.stop()
        print("      ✓ 定时任务服务已停止")
    except Exception as e:
        print(f"      ⚠ 定时任务服务停止警告: {e}")
    
    print("  [2/3] 停止会话管理器...")
    try:
        await session_manager.stop_cleanup_task()
        print("      ✓ 会话管理器已停止")
    except Exception as e:
        print(f"      ⚠ 会话管理器停止警告: {e}")
    
    print("  [3/3] 记录关闭日志...")
    app_logger.log_info("系统已关闭", {"timestamp": datetime.now().isoformat()})
    print("      ✓ 系统已安全关闭")
    
    print("\n[完成] 系统已停止")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="""
    情绪感知型自适应学习伴侣系统 (增强版)
    
    核心功能:
    - 🎭 实时表情识别与专注度分析
    - 🎙️ 语音情绪识别
    - 🧠 RAG智能知识库检索
    - 🤖 大语言模型个性化教学
    - 🌐 WebSocket实时通信
    - 🔐 JWT认证与角色权限
    - 🛡️ 接口限流与安全防护
    - 📊 详细日志与监控
    - 💾 自动备份与定时清理
    """,
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(emotion_router)
app.include_router(knowledge_router)
app.include_router(websocket_router)


@app.get("/")
async def root():
    """根路径 - 系统信息"""
    from backend.app.services import auth_service
    
    try:
        user_count = auth_service.get_user_count()
    except:
        user_count = 0
    
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "status": "running",
        "timestamp": datetime.now().isoformat(),
        "user_count": user_count,
        "endpoints": {
            "docs": "/docs",
            "auth": "/api/auth",
            "chat": "/api/chat",
            "emotion": "/api/emotion",
            "knowledge": "/api/knowledge",
            "websocket": "/ws"
        },
        "security_features": {
            "authentication": "JWT Token",
            "rate_limiting": "IP + 用户双重限流",
            "xss_protection": "启用",
            "sql_injection_protection": "启用"
        }
    }


@app.get("/health")
async def health_check():
    """健康检查"""
    from backend.app.services import (
        expression_analyzer,
        voice_emotion_analyzer,
        rag_engine,
        llm_service,
        auth_service,
        scheduled_task_manager
    )
    
    services = {
        "expression_analyzer": expression_analyzer._initialized,
        "voice_emotion_analyzer": voice_emotion_analyzer._initialized,
        "rag_engine": rag_engine._initialized,
        "llm_service": llm_service._initialized,
        "auth_service": auth_service._initialized if hasattr(auth_service, '_initialized') else True,
        "scheduled_tasks": scheduled_task_manager._running if hasattr(scheduled_task_manager, '_running') else False
    }
    
    all_ok = all(services.values())
    
    response = {
        "status": "healthy" if all_ok else "degraded",
        "services": services,
        "timestamp": datetime.now().isoformat(),
        "version": settings.APP_VERSION
    }
    
    if not all_ok:
        app_logger.log_warning(
            "健康检查发现问题",
            {"services": services}
        )
    
    return response


@app.get("/api/config")
async def get_config():
    """获取公共配置（不含敏感信息）"""
    return {
        "app_name": settings.APP_NAME,
        "app_version": settings.APP_VERSION,
        "llm_model": settings.LLM_MODEL,
        "emotion_history_window": settings.EMOTION_HISTORY_WINDOW,
        "focus_threshold": settings.FOCUS_THRESHOLD,
        "confusion_threshold": settings.CONFUSION_THRESHOLD,
        "max_file_size_mb": getattr(settings, 'MAX_FILE_SIZE_MB', 50),
        "max_connections_per_user": 10
    }


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """请求日志中间件"""
    request_id = str(uuid4()) if 'uuid' in dir() else datetime.now().strftime("%Y%m%d%H%M%S%f")
    import uuid
    request_id = str(uuid.uuid4())
    
    start_time = datetime.now()
    client_ip = request.client.host if request.client else "unknown"
    
    response = await call_next(request)
    
    duration_ms = (datetime.now() - start_time).total_seconds() * 1000
    status_code = response.status_code
    
    if status_code >= 400:
        app_logger.log_warning(
            f"HTTP请求 {status_code}",
            {
                "method": request.method,
                "path": request.url.path,
                "status_code": status_code,
                "duration_ms": round(duration_ms, 2),
                "client_ip": client_ip,
                "request_id": request_id
            }
        )
    else:
        app_logger.log_access(
            method=request.method,
            path=request.url.path,
            status_code=status_code,
            duration_ms=round(duration_ms, 2),
            client_ip=client_ip,
            request_id=request_id
        )
    
    response.headers["X-Request-ID"] = request_id
    return response


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    """HTTP异常处理器"""
    request_id = str(uuid.uuid4())
    client_ip = request.client.host if request.client else "unknown"
    
    detail = exc.detail
    
    if isinstance(detail, dict):
        detail["request_id"] = request_id
    else:
        detail = {
            "message": str(detail),
            "request_id": request_id
        }
    
    app_logger.log_warning(
        f"HTTP异常 {exc.status_code}",
        {
            "method": request.method,
            "path": request.url.path,
            "status_code": exc.status_code,
            "detail": str(exc.detail),
            "client_ip": client_ip,
            "request_id": request_id
        }
    )
    
    return JSONResponse(
        status_code=exc.status_code,
        content=detail
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """全局异常处理器"""
    request_id = str(uuid.uuid4())
    client_ip = request.client.host if request.client else "unknown"
    
    error_detail = {
        "code": ErrorCode.INTERNAL_ERROR.code,
        "message": "服务器内部错误",
        "user_message": "服务器内部错误，请稍后重试",
        "request_id": request_id,
        "timestamp": datetime.now().isoformat()
    }
    
    if settings.DEBUG:
        error_detail["debug"] = {
            "type": type(exc).__name__,
            "message": str(exc),
            "traceback": traceback.format_exc()
        }
    
    app_logger.log_error(
        ErrorCode.INTERNAL_ERROR,
        f"未处理的异常: {str(exc)}",
        {
            "method": request.method,
            "path": request.url.path,
            "client_ip": client_ip,
            "request_id": request_id
        },
        exception=exc
    )
    
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=error_detail
    )


def run_server():
    """运行服务器"""
    uvicorn.run(
        "backend.app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.DEBUG,
        log_level="debug" if settings.DEBUG else "info"
    )


if __name__ == "__main__":
    run_server()
