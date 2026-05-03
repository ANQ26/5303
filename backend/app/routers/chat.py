"""
聊天API路由 (增强版)
Chat API Routes (Enhanced)

新增功能:
- 登录鉴权
- 接口限流
- 输入内容安全校验
- 详细日志
- 更清晰的错误信息
"""

import json
import uuid
from datetime import datetime
from typing import Optional
from fastapi import (
    APIRouter,
    HTTPException,
    Depends,
    Query,
    Request,
    status
)
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, validator

from backend.app.config import settings
from backend.app.models import (
    ChatMessage,
    AdaptiveResponse,
    LearningPathRecommendation,
    MultiModalState,
    RAGSearchResult
)
from backend.app.services import (
    llm_service,
    rag_engine,
    session_manager,
    rate_limiter,
    app_logger,
    security_validator,
    ErrorCode,
    log_and_create_error
)
from backend.app.routers.auth import (
    get_current_user
)

router = APIRouter(prefix="/api/chat", tags=["Chat"])


class ChatRequest(BaseModel):
    """聊天请求"""
    message: str = Field(..., min_length=1, max_length=10000, description="用户消息")
    session_id: Optional[str] = Field(default=None, description="会话ID")
    context: Optional[list] = Field(default=None, description="上下文")
    
    @validator('message')
    def validate_message(cls, v):
        result = security_validator.validate_string(
            v,
            min_length=1,
            max_length=10000,
            check_dangerous=True
        )
        if not result.valid:
            raise ValueError('; '.join(result.errors))
        return result.sanitized_value


class ChatResponse(BaseModel):
    """聊天响应"""
    response: AdaptiveResponse
    session_id: str
    user_id: Optional[str] = None


class LearningPathRequest(BaseModel):
    """学习路径请求"""
    current_topic: str = Field(..., min_length=1, max_length=500, description="当前主题")
    session_id: str = Field(..., description="会话ID")
    
    @validator('current_topic')
    def validate_topic(cls, v):
        result = security_validator.validate_string(
            v,
            min_length=1,
            max_length=500,
            check_dangerous=True
        )
        if not result.valid:
            raise ValueError('; '.join(result.errors))
        return result.sanitized_value


@router.post("/send", response_model=ChatResponse)
async def send_message(
    request: Request,
    body: ChatRequest,
    user: dict = Depends(get_current_user)
):
    """
    发送消息并获取响应
    
    权限: 已登录用户
    限流: 100次/分钟/用户
    
    这是核心的聊天接口，会：
    1. 获取用户当前的多模态状态（情绪、专注度等）
    2. 使用RAG检索相关上下文
    3. 根据学习状态动态调整教学策略
    4. 生成个性化响应
    """
    request_id = str(uuid.uuid4())
    client_ip = request.client.host if request.client else "unknown"
    user_id = user["id"]
    
    start_time = datetime.now()
    
    allowed, limit_info = rate_limiter.check_user_rate_limit(user_id, "user_chat")
    if not allowed:
        error_detail = log_and_create_error(
            code=ErrorCode.RATE_LIMIT_EXCEEDED,
            user_message="消息发送过于频繁，请稍后再试",
            details=limit_info,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=error_detail.to_dict()
        )
    
    session_id = body.session_id
    
    try:
        if not session_id:
            session_id = await session_manager.create_session(user_id)
        else:
            session = await session_manager.get_session(session_id)
            if not session:
                session_id = await session_manager.create_session(user_id)
        
        app_logger.log_debug(
            f"用户 {user['username']} 发送消息",
            {
                "session_id": session_id,
                "message_length": len(body.message),
                "user_id": user_id,
                "request_id": request_id
            }
        )
        
        current_state = await session_manager.get_current_state(session_id)
        
        if current_state is None:
            from backend.app.models import FacialAnalysisResult, LearningState, EmotionType
            current_state = MultiModalState(
                timestamp=datetime.now(),
                facial=FacialAnalysisResult(
                    timestamp=datetime.now(),
                    face_detected=False,
                    focus_score=0.5,
                    confusion_score=0.0,
                    engagement_score=0.5
                ),
                overall_focus=0.5,
                overall_confusion=0.0,
                overall_engagement=0.5,
                learning_state=LearningState.FOCUSED,
                dominant_emotion=EmotionType.NEUTRAL
            )
        
        history = await session_manager.get_chat_history(session_id)
        context = rag_engine.get_context_for_chat(body.message, history)
        
        await session_manager.add_chat_message(
            session_id,
            ChatMessage(
                role="user",
                content=body.message,
                learning_state=current_state.learning_state
            )
        )
        
        response = await llm_service.generate_response(
            user_message=body.message,
            state=current_state,
            context=context,
            history=history
        )
        
        await session_manager.add_chat_message(
            session_id,
            ChatMessage(
                role="assistant",
                content=response.message,
                learning_state=current_state.learning_state
            )
        )
        
        duration = (datetime.now() - start_time).total_seconds() * 1000
        
        app_logger.log_access(
            method="POST",
            path="/api/chat/send",
            status_code=200,
            duration_ms=duration,
            client_ip=client_ip,
            user_id=user_id,
            request_id=request_id
        )
        
        return ChatResponse(
            response=response,
            session_id=session_id,
            user_id=user_id
        )
        
    except HTTPException:
        duration = (datetime.now() - start_time).total_seconds() * 1000
        app_logger.log_access(
            method="POST",
            path="/api/chat/send",
            status_code=400,
            duration_ms=duration,
            client_ip=client_ip,
            user_id=user_id,
            request_id=request_id
        )
        raise
    except Exception as e:
        error_detail = log_and_create_error(
            code=ErrorCode.LLM_SERVICE_ERROR,
            message=str(e),
            user_message="AI服务暂时不可用，请稍后重试",
            exception=e,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_detail.to_dict()
        )


@router.post("/stream")
async def stream_message(
    request: Request,
    body: ChatRequest,
    user: dict = Depends(get_current_user)
):
    """
    流式响应接口
    
    权限: 已登录用户
    限流: 100次/分钟/用户
    
    使用SSE（Server-Sent Events）返回流式响应
    """
    request_id = str(uuid.uuid4())
    client_ip = request.client.host if request.client else "unknown"
    user_id = user["id"]
    
    allowed, limit_info = rate_limiter.check_user_rate_limit(user_id, "user_chat")
    if not allowed:
        error_detail = log_and_create_error(
            code=ErrorCode.RATE_LIMIT_EXCEEDED,
            user_message="消息发送过于频繁，请稍后再试",
            details=limit_info,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=error_detail.to_dict()
        )
    
    session_id = body.session_id
    
    try:
        if not session_id:
            session_id = await session_manager.create_session(user_id)
        else:
            session = await session_manager.get_session(session_id)
            if not session:
                session_id = await session_manager.create_session(user_id)
        
        app_logger.log_debug(
            f"用户 {user['username']} 发送流式消息",
            {
                "session_id": session_id,
                "user_id": user_id,
                "request_id": request_id
            }
        )
        
        current_state = await session_manager.get_current_state(session_id)
        
        if current_state is None:
            from backend.app.models import FacialAnalysisResult, LearningState, EmotionType
            current_state = MultiModalState(
                timestamp=datetime.now(),
                facial=FacialAnalysisResult(
                    timestamp=datetime.now(),
                    face_detected=False,
                    focus_score=0.5,
                    confusion_score=0.0,
                    engagement_score=0.5
                ),
                overall_focus=0.5,
                overall_confusion=0.0,
                overall_engagement=0.5,
                learning_state=LearningState.FOCUSED,
                dominant_emotion=EmotionType.NEUTRAL
            )
        
        history = await session_manager.get_chat_history(session_id)
        context = rag_engine.get_context_for_chat(body.message, history)
        
        await session_manager.add_chat_message(
            session_id,
            ChatMessage(
                role="user",
                content=body.message,
                learning_state=current_state.learning_state
            )
        )
        
        async def generate():
            full_response = ""
            try:
                async for chunk in llm_service.generate_stream_response(
                    user_message=body.message,
                    state=current_state,
                    context=context,
                    history=history
                ):
                    full_response += chunk
                    data = {
                        "type": "chunk",
                        "content": chunk,
                        "session_id": session_id,
                        "request_id": request_id
                    }
                    yield f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
                
                strategy = llm_service.pedagogy_engine.analyze_state(current_state)
                final_data = {
                    "type": "complete",
                    "content": full_response,
                    "tone": strategy.get("tone", "neutral").value if hasattr(strategy.get("tone", "neutral"), 'value') else strategy.get("tone", "neutral"),
                    "content_density": strategy.get("density", "normal").value if hasattr(strategy.get("density", "normal"), 'value') else strategy.get("density", "normal"),
                    "ui_color_suggestion": strategy.get("color_theme", "default").value if hasattr(strategy.get("color_theme", "default"), 'value') else strategy.get("color_theme", "default"),
                    "learning_state": current_state.learning_state.value,
                    "session_id": session_id,
                    "request_id": request_id
                }
                yield f"data: {json.dumps(final_data, ensure_ascii=False)}\n\n"
                
                await session_manager.add_chat_message(
                    session_id,
                    ChatMessage(
                        role="assistant",
                        content=full_response,
                        learning_state=current_state.learning_state
                    )
                )
                
                app_logger.log_info(
                    "流式响应完成",
                    {
                        "session_id": session_id,
                        "response_length": len(full_response),
                        "user_id": user_id,
                        "request_id": request_id
                    }
                )
                
            except Exception as e:
                error_data = {
                    "type": "error",
                    "message": "流式响应错误",
                    "request_id": request_id
                }
                yield f"data: {json.dumps(error_data, ensure_ascii=False)}\n\n"
                
                error_detail = log_and_create_error(
                    code=ErrorCode.LLM_SERVICE_ERROR,
                    message=str(e),
                    exception=e,
                    request_id=request_id
                )
                app_logger.log_warning(
                    f"流式响应错误: {str(e)}",
                    {"request_id": request_id}
                )
        
        return StreamingResponse(
            generate(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
                "X-Request-ID": request_id
            }
        )
        
    except HTTPException:
        raise
    except Exception as e:
        error_detail = log_and_create_error(
            code=ErrorCode.LLM_SERVICE_ERROR,
            message=str(e),
            user_message="AI服务暂时不可用，请稍后重试",
            exception=e,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_detail.to_dict()
        )


@router.post("/learning-path", response_model=LearningPathRecommendation)
async def get_learning_path(
    request: Request,
    body: LearningPathRequest,
    user: dict = Depends(get_current_user)
):
    """
    获取学习路径推荐
    
    权限: 已登录用户
    限流: 30次/分钟/用户
    
    根据用户当前的学习状态和主题，推荐下一步学习内容
    """
    request_id = str(uuid.uuid4())
    user_id = user["id"]
    
    allowed, limit_info = rate_limiter.check_user_rate_limit(user_id, "user_heavy")
    if not allowed:
        error_detail = log_and_create_error(
            code=ErrorCode.RATE_LIMIT_EXCEEDED,
            user_message="请求过于频繁，请稍后再试",
            details=limit_info,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=error_detail.to_dict()
        )
    
    try:
        session = await session_manager.get_session(body.session_id)
        if not session:
            error_detail = log_and_create_error(
                code=ErrorCode.SESSION_NOT_FOUND,
                user_message="会话不存在或已过期",
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=error_detail.to_dict()
            )
        
        current_state = await session_manager.get_current_state(body.session_id)
        history = await session_manager.get_chat_history(body.session_id)
        
        if current_state is None:
            from backend.app.models import LearningState, EmotionType, MultiModalState
            current_state = MultiModalState(
                timestamp=datetime.now(),
                overall_focus=0.5,
                overall_confusion=0.0,
                overall_engagement=0.5,
                learning_state=LearningState.FOCUSED,
                dominant_emotion=EmotionType.NEUTRAL
            )
        
        recommendation = llm_service.recommend_learning_path(
            current_topic=body.current_topic,
            state=current_state,
            history=history
        )
        
        app_logger.log_debug(
            "学习路径推荐生成",
            {
                "topic": body.current_topic,
                "session_id": body.session_id,
                "user_id": user_id,
                "request_id": request_id
            }
        )
        
        return recommendation
        
    except HTTPException:
        raise
    except Exception as e:
        error_detail = log_and_create_error(
            code=ErrorCode.INTERNAL_ERROR,
            message=str(e),
            exception=e,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_detail.to_dict()
        )


@router.get("/history/{session_id}")
async def get_chat_history(
    request: Request,
    session_id: str,
    user: dict = Depends(get_current_user)
):
    """
    获取会话历史
    
    权限: 已登录用户
    """
    request_id = str(uuid.uuid4())
    
    try:
        session = await session_manager.get_session(session_id)
        if not session:
            error_detail = log_and_create_error(
                code=ErrorCode.SESSION_NOT_FOUND,
                user_message="会话不存在或已过期",
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=error_detail.to_dict()
            )
        
        history = await session_manager.get_chat_history(session_id)
        
        return {
            "session_id": session_id,
            "total_messages": len(history),
            "messages": [
                {
                    "role": msg.role,
                    "content": msg.content,
                    "timestamp": msg.timestamp.isoformat(),
                    "learning_state": msg.learning_state.value if msg.learning_state else None
                }
                for msg in history
            ]
        }
        
    except HTTPException:
        raise
    except Exception as e:
        error_detail = log_and_create_error(
            code=ErrorCode.INTERNAL_ERROR,
            message=str(e),
            exception=e,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_detail.to_dict()
        )


@router.get("/stats/{session_id}")
async def get_chat_stats(
    request: Request,
    session_id: str,
    user: dict = Depends(get_current_user)
):
    """
    获取会话统计信息（情绪、学习状态等）
    
    权限: 已登录用户
    """
    request_id = str(uuid.uuid4())
    
    try:
        session = await session_manager.get_session(session_id)
        if not session:
            error_detail = log_and_create_error(
                code=ErrorCode.SESSION_NOT_FOUND,
                user_message="会话不存在或已过期",
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=error_detail.to_dict()
            )
        
        stats = await session_manager.get_emotion_stats(session_id)
        current_state = await session_manager.get_current_state(session_id)
        
        return {
            "session_id": session_id,
            "stats": stats,
            "current_state": current_state.model_dump() if current_state else None
        }
        
    except HTTPException:
        raise
    except Exception as e:
        error_detail = log_and_create_error(
            code=ErrorCode.INTERNAL_ERROR,
            message=str(e),
            exception=e,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_detail.to_dict()
        )


@router.post("/new-session")
async def create_new_session(
    request: Request,
    user: dict = Depends(get_current_user)
):
    """
    创建新会话
    
    权限: 已登录用户
    """
    request_id = str(uuid.uuid4())
    user_id = user["id"]
    
    try:
        session_id = await session_manager.create_session(user_id)
        
        app_logger.log_info(
            f"用户 {user['username']} 创建新会话",
            {
                "session_id": session_id,
                "user_id": user_id,
                "request_id": request_id
            }
        )
        
        return {
            "session_id": session_id,
            "user_id": user_id,
            "created_at": datetime.now().isoformat(),
            "request_id": request_id
        }
        
    except Exception as e:
        error_detail = log_and_create_error(
            code=ErrorCode.SESSION_ERROR,
            message=str(e),
            user_message="创建会话失败，请稍后重试",
            exception=e,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_detail.to_dict()
        )


@router.post("/end-session/{session_id}")
async def end_session(
    request: Request,
    session_id: str,
    user: dict = Depends(get_current_user)
):
    """
    结束会话
    
    权限: 已登录用户
    """
    request_id = str(uuid.uuid4())
    
    try:
        session = await session_manager.get_session(session_id)
        if not session:
            error_detail = log_and_create_error(
                code=ErrorCode.SESSION_NOT_FOUND,
                user_message="会话不存在或已过期",
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=error_detail.to_dict()
            )
        
        success = await session_manager.end_session(session_id)
        
        app_logger.log_info(
            f"用户 {user['username']} 结束会话",
            {
                "session_id": session_id,
                "request_id": request_id
            }
        )
        
        return {
            "session_id": session_id,
            "success": success,
            "ended_at": datetime.now().isoformat(),
            "request_id": request_id
        }
        
    except HTTPException:
        raise
    except Exception as e:
        error_detail = log_and_create_error(
            code=ErrorCode.SESSION_ERROR,
            message=str(e),
            exception=e,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_detail.to_dict()
        )
