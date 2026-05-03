"""
聊天API路由
Chat API Routes
"""

import json
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, HTTPException, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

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
    session_manager
)

router = APIRouter(prefix="/api/chat", tags=["Chat"])


class ChatRequest(BaseModel):
    """聊天请求"""
    message: str
    session_id: Optional[str] = None
    user_id: Optional[str] = None
    context: Optional[list] = None


class ChatResponse(BaseModel):
    """聊天响应"""
    response: AdaptiveResponse
    session_id: str
    user_id: Optional[str] = None


class LearningPathRequest(BaseModel):
    """学习路径请求"""
    current_topic: str
    session_id: str


@router.post("/send", response_model=ChatResponse)
async def send_message(request: ChatRequest):
    """
    发送消息并获取响应
    
    这是核心的聊天接口，会：
    1. 获取用户当前的多模态状态（情绪、专注度等）
    2. 使用RAG检索相关上下文
    3. 根据学习状态动态调整教学策略
    4. 生成个性化响应
    """
    session_id = request.session_id
    
    if not session_id:
        session_id = await session_manager.create_session(request.user_id)
    else:
        session = await session_manager.get_session(session_id)
        if not session:
            session_id = await session_manager.create_session(request.user_id)
    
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
    
    context = rag_engine.get_context_for_chat(request.message, history)
    
    await session_manager.add_chat_message(
        session_id,
        ChatMessage(
            role="user",
            content=request.message,
            learning_state=current_state.learning_state
        )
    )
    
    response = await llm_service.generate_response(
        user_message=request.message,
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
    
    return ChatResponse(
        response=response,
        session_id=session_id,
        user_id=request.user_id
    )


@router.post("/stream")
async def stream_message(request: ChatRequest):
    """
    流式响应接口
    
    使用SSE（Server-Sent Events）返回流式响应
    """
    session_id = request.session_id
    
    if not session_id:
        session_id = await session_manager.create_session(request.user_id)
    else:
        session = await session_manager.get_session(session_id)
        if not session:
            session_id = await session_manager.create_session(request.user_id)
    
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
    context = rag_engine.get_context_for_chat(request.message, history)
    
    await session_manager.add_chat_message(
        session_id,
        ChatMessage(
            role="user",
            content=request.message,
            learning_state=current_state.learning_state
        )
    )
    
    async def generate():
        full_response = ""
        async for chunk in llm_service.generate_stream_response(
            user_message=request.message,
            state=current_state,
            context=context,
            history=history
        ):
            full_response += chunk
            data = {
                "type": "chunk",
                "content": chunk,
                "session_id": session_id
            }
            yield f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
        
        strategy = llm_service.pedagogy_engine.analyze_state(current_state)
        final_data = {
            "type": "complete",
            "content": full_response,
            "tone": strategy.get("tone", "neutral").value,
            "content_density": strategy.get("density", "normal").value,
            "ui_color_suggestion": strategy.get("color_theme", "default").value,
            "learning_state": current_state.learning_state.value,
            "session_id": session_id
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
    
    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )


@router.post("/learning-path", response_model=LearningPathRecommendation)
async def get_learning_path(request: LearningPathRequest):
    """
    获取学习路径推荐
    
    根据用户当前的学习状态和主题，推荐下一步学习内容
    """
    session = await session_manager.get_session(request.session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    
    current_state = await session_manager.get_current_state(request.session_id)
    history = await session_manager.get_chat_history(request.session_id)
    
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
        current_topic=request.current_topic,
        state=current_state,
        history=history
    )
    
    return recommendation


@router.get("/history/{session_id}")
async def get_chat_history(session_id: str):
    """获取会话历史"""
    session = await session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    
    history = await session_manager.get_chat_history(session_id)
    
    return {
        "session_id": session_id,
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


@router.get("/stats/{session_id}")
async def get_chat_stats(session_id: str):
    """获取会话统计信息（情绪、学习状态等）"""
    session = await session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    
    stats = await session_manager.get_emotion_stats(session_id)
    current_state = await session_manager.get_current_state(session_id)
    
    return {
        "session_id": session_id,
        "stats": stats,
        "current_state": current_state.model_dump() if current_state else None
    }


@router.post("/new-session")
async def create_new_session(user_id: Optional[str] = None):
    """创建新会话"""
    session_id = await session_manager.create_session(user_id)
    return {
        "session_id": session_id,
        "user_id": user_id,
        "created_at": datetime.now().isoformat()
    }


@router.post("/end-session/{session_id}")
async def end_session(session_id: str):
    """结束会话"""
    success = await session_manager.end_session(session_id)
    return {
        "session_id": session_id,
        "success": success
    }
