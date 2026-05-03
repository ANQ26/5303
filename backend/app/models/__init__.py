"""
数据模型定义
Data Model Definitions
"""

from datetime import datetime
from typing import Optional, Dict, List, Any
from enum import Enum
from pydantic import BaseModel, Field


class EmotionType(str, Enum):
    """表情/情绪类型枚举"""
    HAPPY = "happy"
    SAD = "sad"
    ANGRY = "angry"
    FEAR = "fear"
    SURPRISE = "surprise"
    DISGUST = "disgust"
    NEUTRAL = "neutral"
    CONFUSED = "confused"
    FOCUSED = "focused"
    BORED = "bored"


class LearningState(str, Enum):
    """学习状态枚举"""
    UNDERSTANDING = "understanding"
    CONFUSED = "confused"
    FOCUSED = "focused"
    BORED = "bored"
    FRUSTRATED = "frustrated"
    EXCITED = "excited"


class VoiceEmotion(str, Enum):
    """语音情绪类型"""
    HAPPY = "happy"
    SAD = "sad"
    ANGRY = "angry"
    FEAR = "fear"
    NEUTRAL = "neutral"
    CALM = "calm"
    DISGUST = "disgust"
    SURPRISE = "surprise"


class EmotionScore(BaseModel):
    """情绪分数"""
    emotion: EmotionType
    score: float = Field(ge=0.0, le=1.0)
    confidence: float = Field(ge=0.0, le=1.0, default=1.0)


class FacialAnalysisResult(BaseModel):
    """面部表情分析结果"""
    timestamp: datetime
    face_detected: bool = False
    
    primary_emotion: Optional[EmotionType] = None
    emotion_scores: Dict[EmotionType, float] = {}
    
    focus_score: float = Field(ge=0.0, le=1.0, default=0.5)
    confusion_score: float = Field(ge=0.0, le=1.0, default=0.0)
    engagement_score: float = Field(ge=0.0, le=1.0, default=0.5)
    
    head_pose: Optional[Dict[str, float]] = None
    eye_openness: Optional[float] = None
    blink_rate: Optional[float] = None
    
    frame_width: int = 0
    frame_height: int = 0


class VoiceAnalysisResult(BaseModel):
    """语音情绪分析结果"""
    timestamp: datetime
    voice_detected: bool = False
    
    primary_emotion: Optional[VoiceEmotion] = None
    emotion_scores: Dict[VoiceEmotion, float] = {}
    
    pitch_mean: Optional[float] = None
    pitch_std: Optional[float] = None
    speech_rate: Optional[float] = None
    intensity_mean: Optional[float] = None
    
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)
    audio_duration: float = 0.0


class MultiModalState(BaseModel):
    """多模态融合状态"""
    timestamp: datetime
    
    facial: Optional[FacialAnalysisResult] = None
    voice: Optional[VoiceAnalysisResult] = None
    
    overall_focus: float = Field(ge=0.0, le=1.0, default=0.5)
    overall_confusion: float = Field(ge=0.0, le=1.0, default=0.0)
    overall_engagement: float = Field(ge=0.0, le=1.0, default=0.5)
    
    learning_state: LearningState = LearningState.FOCUSED
    dominant_emotion: EmotionType = EmotionType.NEUTRAL


class ChatMessage(BaseModel):
    """聊天消息"""
    role: str  # "user", "assistant", "system"
    content: str
    timestamp: datetime = Field(default_factory=datetime.now)
    
    emotion_context: Optional[Dict[str, Any]] = None
    learning_state: Optional[LearningState] = None


class LearningPathRecommendation(BaseModel):
    """学习路径推荐"""
    current_topic: str
    recommended_next_topics: List[str] = []
    difficulty_adjustment: str = "maintain"  # "easier", "maintain", "harder"
    
    explanation: str = ""
    reason: str = ""
    
    related_resources: List[str] = []


class AdaptiveResponse(BaseModel):
    """自适应响应 - 包含LLM生成内容和界面调整建议"""
    message: str
    tone: str = "neutral"  # "encouraging", "patient", "challenging", "neutral"
    
    content_density: str = "normal"  # "sparse", "normal", "dense"
    ui_color_suggestion: str = "default"  # "calming", "energizing", "focused", "default"
    
    learning_state: LearningState
    confidence: float = Field(ge=0.0, le=1.0, default=0.8)
    
    related_context: Optional[List[str]] = None
    follow_up_suggestions: List[str] = []


class RAGSearchResult(BaseModel):
    """RAG检索结果"""
    query: str
    results: List[Dict[str, Any]] = []
    
    total_results: int = 0
    search_time_ms: float = 0.0
    
    relevance_scores: List[float] = []


class SessionState(BaseModel):
    """会话状态"""
    session_id: str
    user_id: Optional[str] = None
    
    start_time: datetime = Field(default_factory=datetime.now)
    last_activity: datetime = Field(default_factory=datetime.now)
    
    emotion_history: List[MultiModalState] = []
    message_history: List[ChatMessage] = []
    
    current_topic: Optional[str] = None
    learning_progress: Dict[str, Any] = {}
    
    is_active: bool = True


class WebSocketMessage(BaseModel):
    """WebSocket消息格式"""
    type: str  # "frame", "audio", "text", "ping", "state"
    data: Optional[Dict[str, Any]] = None
    timestamp: datetime = Field(default_factory=datetime.now)
    
    session_id: Optional[str] = None


class WebSocketResponse(BaseModel):
    """WebSocket响应格式"""
    type: str  # "analysis", "response", "error", "state"
    data: Optional[Dict[str, Any]] = None
    timestamp: datetime = Field(default_factory=datetime.now)
