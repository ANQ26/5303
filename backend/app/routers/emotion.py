"""
表情分析API路由
Emotion Analysis API Routes
"""

import base64
from typing import Optional
from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from backend.app.models import (
    FacialAnalysisResult,
    VoiceAnalysisResult,
    MultiModalState
)
from backend.app.services import (
    expression_analyzer,
    voice_emotion_analyzer,
    session_manager
)

router = APIRouter(prefix="/api/emotion", tags=["Emotion Analysis"])


class FrameData(BaseModel):
    """图像帧数据"""
    frame: str
    session_id: Optional[str] = None
    width: int = 640
    height: int = 480


class AudioData(BaseModel):
    """音频数据"""
    audio: str
    session_id: Optional[str] = None


class EmotionStateResponse(BaseModel):
    """情绪状态响应"""
    state: MultiModalState
    session_id: Optional[str] = None


@router.post("/analyze-frame")
async def analyze_frame(data: FrameData):
    """
    分析单帧图像的表情
    
    支持base64编码的图像帧
    """
    try:
        result = expression_analyzer.analyze_base64_frame(data.frame)
        
        session_state = None
        if data.session_id:
            session = await session_manager.get_session(data.session_id)
            if session:
                session_state = await session_manager.update_facial_state(
                    data.session_id, result)
        
        response_data = result.model_dump()
        response_data["timestamp"] = response_data["timestamp"].isoformat()
        if response_data.get("primary_emotion"):
            response_data["primary_emotion"] = response_data["primary_emotion"].value
        if response_data.get("emotion_scores"):
                response_data["emotion_scores"] = {
                k.value: v for k, v in response_data["emotion_scores"].items()
            }
        
        return JSONResponse(content={
            "analysis": response_data,
            "session_state": session_state.model_dump() if session_state else None
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/analyze-frame-upload")
async def analyze_frame_upload(
    file: UploadFile = File(...),
    session_id: Optional[str] = Form(None)
):
    """
    上传图像文件进行表情分析
    """
    try:
        contents = await file.read()
        
        result = expression_analyzer.analyze_frame(contents)
        
        session_state = None
        if session_id:
            session = await session_manager.get_session(session_id)
            if session:
                session_state = await session_manager.update_facial_state(
                    session_id, result)
        
        response_data = result.model_dump()
        response_data["timestamp"] = response_data["timestamp"].isoformat()
        if response_data.get("primary_emotion"):
            response_data["primary_emotion"] = response_data["primary_emotion"].value
        if response_data.get("emotion_scores"):
            response_data["emotion_scores"] = {
                k.value: v for k, v in response_data["emotion_scores"].items()
            }
        
        return {
            "analysis": response_data,
            "session_state": session_state.model_dump() if session_state else None
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/analyze-audio")
async def analyze_audio(data: AudioData):
    """
    分析音频的情绪
    """
    try:
        result = voice_emotion_analyzer.analyze_base64_audio(data.audio)
        
        session_state = None
        if data.session_id and result.voice_detected:
            session = await session_manager.get_session(data.session_id)
            if session:
                session_state = await session_manager.update_voice_state(
                    data.session_id, result)
        
        response_data = result.model_dump()
        response_data["timestamp"] = response_data["timestamp"].isoformat()
        if response_data.get("primary_emotion"):
            response_data["primary_emotion"] = response_data["primary_emotion"].value
        if response_data.get("emotion_scores"):
            response_data["emotion_scores"] = {
                k.value: v for k, v in response_data["emotion_scores"].items()
            }
        
        return {
            "analysis": response_data,
            "session_state": session_state.model_dump() if session_state else None
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/analyze-audio-upload")
async def analyze_audio_upload(
    file: UploadFile = File(...),
    session_id: Optional[str] = Form(None)
):
    """
    上传音频文件进行情绪分析
    """
    try:
        contents = await file.read()
        
        result = voice_emotion_analyzer.analyze_audio(contents)
        
        session_state = None
        if session_id and result.voice_detected:
            session = await session_manager.get_session(session_id)
            if session:
                session_state = await session_manager.update_voice_state(
                    session_id, result)
        
        response_data = result.model_dump()
        response_data["timestamp"] = response_data["timestamp"].isoformat()
        if response_data.get("primary_emotion"):
            response_data["primary_emotion"] = response_data["primary_emotion"].value
        if response_data.get("emotion_scores"):
            response_data["emotion_scores"] = {
                k.value: v for k, v in response_data["emotion_scores"].items()
            }
        
        return {
            "analysis": response_data,
            "session_state": session_state.model_dump() if session_state else None
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/state/{session_id}")
async def get_emotion_state(session_id: str):
    """
    获取会话当前的多模态情绪状态
    """
    session = await session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    
    state = await session_manager.get_current_state(session_id)
    if not state:
        raise HTTPException(status_code=404, detail="暂无状态数据")
    
    return state


@router.get("/stats/{session_id}")
async def get_emotion_stats(session_id: str):
    """
    获取会话的情绪统计信息
    """
    session = await session_manager.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")
    
    stats = await session_manager.get_emotion_stats(session_id)
    
    return {
        "session_id": session_id,
        "stats": stats
    }


@router.post("/reset-analyzer")
async def reset_analyzer():
    """
    重置表情分析器的历史记录
    """
    expression_analyzer.reset_history()
    voice_emotion_analyzer.reset_history()
    
    return {
        "status": "success",
        "message": "表情分析器历史已重置"
    }
