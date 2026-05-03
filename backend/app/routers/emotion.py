"""
表情分析API路由 (增强版)
Emotion Analysis API Routes (Enhanced)

新增功能:
- 登录鉴权
- 接口限流
- 详细日志
- 更清晰的错误信息
"""

import base64
import uuid
from datetime import datetime
from typing import Optional
from fastapi import (
    APIRouter,
    HTTPException,
    UploadFile,
    File,
    Form,
    Request,
    status
)
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, validator

from backend.app.models import (
    FacialAnalysisResult,
    VoiceAnalysisResult,
    MultiModalState
)
from backend.app.services import (
    expression_analyzer,
    voice_emotion_analyzer,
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

router = APIRouter(prefix="/api/emotion", tags=["Emotion Analysis"])

MAX_IMAGE_SIZE_MB = 10
MAX_AUDIO_SIZE_MB = 20


class FrameData(BaseModel):
    """图像帧数据"""
    frame: str = Field(..., description="Base64编码的图像帧")
    session_id: Optional[str] = Field(default=None, description="会话ID")
    width: int = Field(default=640, ge=64, le=4096, description="图像宽度")
    height: int = Field(default=480, ge=64, le=4096, description="图像高度")


class AudioData(BaseModel):
    """音频数据"""
    audio: str = Field(..., description="Base64编码的音频")
    session_id: Optional[str] = Field(default=None, description="会话ID")


class EmotionStateResponse(BaseModel):
    """情绪状态响应"""
    state: MultiModalState
    session_id: Optional[str] = None


@router.post("/analyze-frame")
async def analyze_frame(
    request: Request,
    data: FrameData,
    user: dict = Depends(get_current_user)
):
    """
    分析单帧图像的表情
    
    权限: 已登录用户
    限流: 200次/分钟/用户
    
    支持base64编码的图像帧
    """
    request_id = str(uuid.uuid4())
    client_ip = request.client.host if request.client else "unknown"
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
        try:
            frame_bytes = base64.b64decode(data.frame)
        except Exception as e:
            error_detail = log_and_create_error(
                code=ErrorCode.INVALID_INPUT,
                user_message="图像格式错误，请提供有效的Base64编码",
                exception=e,
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=error_detail.to_dict()
            )
        
        size_result = security_validator.validate_file_size(
            len(frame_bytes),
            max_size_mb=MAX_IMAGE_SIZE_MB
        )
        if not size_result.valid:
            error_detail = log_and_create_error(
                code=ErrorCode.FILE_TOO_LARGE,
                user_message=f"图像过大。最大允许 {MAX_IMAGE_SIZE_MB}MB",
                details={
                    "max_size_mb": MAX_IMAGE_SIZE_MB,
                    "current_size_mb": len(frame_bytes) / 1024 / 1024
                },
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=error_detail.to_dict()
            )
        
        result = expression_analyzer.analyze_frame(
            frame_bytes,
            data.width,
            data.height
        )
        
        session_state = None
        if data.session_id:
            session = await session_manager.get_session(data.session_id)
            if session:
                session_state = await session_manager.update_facial_state(
                    data.session_id, result
                )
        
        response_data = result.model_dump()
        response_data["timestamp"] = response_data["timestamp"].isoformat()
        if response_data.get("primary_emotion"):
            response_data["primary_emotion"] = response_data["primary_emotion"].value
        if response_data.get("emotion_scores"):
            response_data["emotion_scores"] = {
                k.value: v for k, v in response_data["emotion_scores"].items()
            }
        
        app_logger.log_debug(
            "表情分析完成",
            {
                "face_detected": result.face_detected,
                "focus_score": result.focus_score,
                "session_id": data.session_id,
                "user_id": user_id,
                "request_id": request_id
            }
        )
        
        return JSONResponse(content={
            "analysis": response_data,
            "session_state": session_state.model_dump() if session_state else None,
            "request_id": request_id
        })
        
    except HTTPException:
        raise
    except Exception as e:
        error_detail = log_and_create_error(
            code=ErrorCode.FACE_ANALYSIS_ERROR,
            message=str(e),
            user_message="表情分析失败，请检查图像格式",
            exception=e,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_detail.to_dict()
        )


@router.post("/analyze-frame-upload")
async def analyze_frame_upload(
    request: Request,
    file: UploadFile = File(...),
    session_id: Optional[str] = Form(None),
    user: dict = Depends(get_current_user)
):
    """
    上传图像文件进行表情分析
    
    权限: 已登录用户
    限流: 200次/分钟/用户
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
        contents = await file.read()
        
        size_result = security_validator.validate_file_size(
            len(contents),
            max_size_mb=MAX_IMAGE_SIZE_MB
        )
        if not size_result.valid:
            error_detail = log_and_create_error(
                code=ErrorCode.FILE_TOO_LARGE,
                user_message=f"图像过大。最大允许 {MAX_IMAGE_SIZE_MB}MB",
                details={
                    "max_size_mb": MAX_IMAGE_SIZE_MB,
                    "current_size_mb": len(contents) / 1024 / 1024
                },
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=error_detail.to_dict()
            )
        
        filename_result = security_validator.validate_filename(file.filename or "unknown.png")
        if not filename_result.valid:
            error_detail = log_and_create_error(
                code=ErrorCode.INVALID_INPUT,
                user_message="文件名包含非法字符",
                details={"filename": file.filename},
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=error_detail.to_dict()
            )
        
        result = expression_analyzer.analyze_frame(contents)
        
        session_state = None
        if session_id:
            session = await session_manager.get_session(session_id)
            if session:
                session_state = await session_manager.update_facial_state(
                    session_id, result
                )
        
        response_data = result.model_dump()
        response_data["timestamp"] = response_data["timestamp"].isoformat()
        if response_data.get("primary_emotion"):
            response_data["primary_emotion"] = response_data["primary_emotion"].value
        if response_data.get("emotion_scores"):
            response_data["emotion_scores"] = {
                k.value: v for k, v in response_data["emotion_scores"].items()
            }
        
        app_logger.log_debug(
            "图像上传表情分析完成",
            {
                "filename": file.filename,
                "file_size": len(contents),
                "face_detected": result.face_detected,
                "session_id": session_id,
                "request_id": request_id
            }
        )
        
        return {
            "analysis": response_data,
            "session_state": session_state.model_dump() if session_state else None,
            "request_id": request_id
        }
        
    except HTTPException:
        raise
    except Exception as e:
        error_detail = log_and_create_error(
            code=ErrorCode.FACE_ANALYSIS_ERROR,
            message=str(e),
            exception=e,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_detail.to_dict()
        )


@router.post("/analyze-audio")
async def analyze_audio(
    request: Request,
    data: AudioData,
    user: dict = Depends(get_current_user)
):
    """
    分析音频的情绪
    
    权限: 已登录用户
    限流: 100次/分钟/用户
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
        try:
            audio_bytes = base64.b64decode(data.audio)
        except Exception as e:
            error_detail = log_and_create_error(
                code=ErrorCode.INVALID_INPUT,
                user_message="音频格式错误，请提供有效的Base64编码",
                exception=e,
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=error_detail.to_dict()
            )
        
        size_result = security_validator.validate_file_size(
            len(audio_bytes),
            max_size_mb=MAX_AUDIO_SIZE_MB
        )
        if not size_result.valid:
            error_detail = log_and_create_error(
                code=ErrorCode.FILE_TOO_LARGE,
                user_message=f"音频过大。最大允许 {MAX_AUDIO_SIZE_MB}MB",
                details={
                    "max_size_mb": MAX_AUDIO_SIZE_MB,
                    "current_size_mb": len(audio_bytes) / 1024 / 1024
                },
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=error_detail.to_dict()
            )
        
        result = voice_emotion_analyzer.analyze_audio(audio_bytes)
        
        session_state = None
        if data.session_id and result.voice_detected:
            session = await session_manager.get_session(data.session_id)
            if session:
                session_state = await session_manager.update_voice_state(
                    data.session_id, result
                )
        
        response_data = result.model_dump()
        response_data["timestamp"] = response_data["timestamp"].isoformat()
        if response_data.get("primary_emotion"):
            response_data["primary_emotion"] = response_data["primary_emotion"].value
        if response_data.get("emotion_scores"):
            response_data["emotion_scores"] = {
                k.value: v for k, v in response_data["emotion_scores"].items()
            }
        
        app_logger.log_debug(
            "语音情绪分析完成",
            {
                "voice_detected": result.voice_detected,
                "session_id": data.session_id,
                "user_id": user_id,
                "request_id": request_id
            }
        )
        
        return {
            "analysis": response_data,
            "session_state": session_state.model_dump() if session_state else None,
            "request_id": request_id
        }
        
    except HTTPException:
        raise
    except Exception as e:
        error_detail = log_and_create_error(
            code=ErrorCode.VOICE_ANALYSIS_ERROR,
            message=str(e),
            exception=e,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_detail.to_dict()
        )


@router.post("/analyze-audio-upload")
async def analyze_audio_upload(
    request: Request,
    file: UploadFile = File(...),
    session_id: Optional[str] = Form(None),
    user: dict = Depends(get_current_user)
):
    """
    上传音频文件进行情绪分析
    
    权限: 已登录用户
    限流: 100次/分钟/用户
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
        contents = await file.read()
        
        size_result = security_validator.validate_file_size(
            len(contents),
            max_size_mb=MAX_AUDIO_SIZE_MB
        )
        if not size_result.valid:
            error_detail = log_and_create_error(
                code=ErrorCode.FILE_TOO_LARGE,
                user_message=f"音频过大。最大允许 {MAX_AUDIO_SIZE_MB}MB",
                details={
                    "max_size_mb": MAX_AUDIO_SIZE_MB,
                    "current_size_mb": len(contents) / 1024 / 1024
                },
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=error_detail.to_dict()
            )
        
        filename_result = security_validator.validate_filename(file.filename or "unknown.wav")
        if not filename_result.valid:
            error_detail = log_and_create_error(
                code=ErrorCode.INVALID_INPUT,
                user_message="文件名包含非法字符",
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=error_detail.to_dict()
            )
        
        result = voice_emotion_analyzer.analyze_audio(contents)
        
        session_state = None
        if session_id and result.voice_detected:
            session = await session_manager.get_session(session_id)
            if session:
                session_state = await session_manager.update_voice_state(
                    session_id, result
                )
        
        response_data = result.model_dump()
        response_data["timestamp"] = response_data["timestamp"].isoformat()
        if response_data.get("primary_emotion"):
            response_data["primary_emotion"] = response_data["primary_emotion"].value
        if response_data.get("emotion_scores"):
            response_data["emotion_scores"] = {
                k.value: v for k, v in response_data["emotion_scores"].items()
            }
        
        app_logger.log_debug(
            "音频上传情绪分析完成",
            {
                "filename": file.filename,
                "file_size": len(contents),
                "voice_detected": result.voice_detected,
                "session_id": session_id,
                "request_id": request_id
            }
        )
        
        return {
            "analysis": response_data,
            "session_state": session_state.model_dump() if session_state else None,
            "request_id": request_id
        }
        
    except HTTPException:
        raise
    except Exception as e:
        error_detail = log_and_create_error(
            code=ErrorCode.VOICE_ANALYSIS_ERROR,
            message=str(e),
            exception=e,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_detail.to_dict()
        )


@router.get("/state/{session_id}")
async def get_emotion_state(
    request: Request,
    session_id: str,
    user: dict = Depends(get_current_user)
):
    """
    获取会话当前的多模态情绪状态
    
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
        
        state = await session_manager.get_current_state(session_id)
        if not state:
            error_detail = log_and_create_error(
                code=ErrorCode.SESSION_NOT_FOUND,
                user_message="暂无状态数据",
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=error_detail.to_dict()
            )
        
        return {
            "state": state.model_dump() if state else None,
            "session_id": session_id,
            "request_id": request_id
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
async def get_emotion_stats(
    request: Request,
    session_id: str,
    user: dict = Depends(get_current_user)
):
    """
    获取会话的情绪统计信息
    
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
        
        return {
            "session_id": session_id,
            "stats": stats,
            "request_id": request_id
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


@router.post("/reset-analyzer")
async def reset_analyzer(
    request: Request,
    user: dict = Depends(get_current_user)
):
    """
    重置表情分析器的历史记录
    
    权限: 已登录用户
    """
    request_id = str(uuid.uuid4())
    
    try:
        expression_analyzer.reset_history()
        voice_emotion_analyzer.reset_history()
        
        app_logger.log_info(
            f"用户 {user['username']} 重置分析器",
            {"user_id": user["id"], "request_id": request_id}
        )
        
        return {
            "status": "success",
            "message": "表情分析器历史已重置",
            "request_id": request_id
        }
        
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
