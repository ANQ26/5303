"""
会话状态管理器
Session State Manager
"""

import asyncio
import uuid
from datetime import datetime, timedelta
from typing import Optional, Dict, Any
from collections import defaultdict
from dataclasses import dataclass, field
from concurrent.futures import ThreadPoolExecutor

from backend.app.config import settings
from backend.app.models import (
    SessionState,
    MultiModalState,
    ChatMessage,
    FacialAnalysisResult,
    VoiceAnalysisResult,
    LearningState,
    EmotionType
)


@dataclass
class SessionData:
    """会话数据"""
    session_id: str
    user_id: Optional[str]
    created_at: datetime
    last_activity: datetime
    multimodal_state: Optional[MultiModalState] = None
    chat_history: list = field(default_factory=list)
    emotion_history: list = field(default_factory=list)
    is_active: bool = True
    
    emotion_buffer: dict = field(default_factory=lambda: {
        "facial": [],
        "voice": []
    })


class SessionManager:
    """
    会话状态管理器
    管理用户会话、历史记录和多模态状态融合
    """
    
    def __init__(self):
        self._sessions: Dict[str, SessionData] = {}
        self._cleanup_task = None
        self._lock = asyncio.Lock()
    
    async def start_cleanup_task(self):
        """启动过期会话清理任务"""
        if self._cleanup_task is not None:
            return
        
        async def cleanup_loop():
            while True:
                await asyncio.sleep(60)
                await self._cleanup_expired_sessions()
        
        self._cleanup_task = asyncio.create_task(cleanup_loop())
    
    async def _cleanup_expired_sessions(self):
        """清理过期会话"""
        now = datetime.now()
        expired_ids = []
        
        async with self._lock:
            for session_id, session in self._sessions.items():
                if not session.is_active:
                    continue
                
                elapsed = (now - session.last_activity).total_seconds()
                if elapsed > settings.MAX_SESSION_DURATION:
                    session.is_active = False
                    expired_ids.append(session_id)
            
            for session_id in expired_ids:
                del self._sessions[session_id]
    
    async def create_session(self, user_id: Optional[str] = None) -> str:
        """
        创建新会话
        
        Args:
            user_id: 可选的用户ID
            
        Returns:
            str: 会话ID
        """
        session_id = str(uuid.uuid4())
        now = datetime.now()
        
        session = SessionData(
            session_id=session_id,
            user_id=user_id,
            created_at=now,
            last_activity=now
        )
        
        async with self._lock:
            self._sessions[session_id] = session
        
        return session_id
    
    async def get_session(self, session_id: str) -> Optional[SessionData]:
        """获取会话"""
        async with self._lock:
            session = self._sessions.get(session_id)
            if session:
                session.last_activity = datetime.now()
            return session
    
    async def update_facial_state(
        self,
        session_id: str,
        facial_result: FacialAnalysisResult
    ) -> Optional[MultiModalState]:
        """
        更新面部表情状态
        
        Args:
            session_id: 会话ID
            facial_result: 面部分析结果
            
        Returns:
            融合后的多模态状态
        """
        session = await self.get_session(session_id)
        if not session:
            return None
        
        session.emotion_buffer["facial"].append(facial_result)
        
        max_buffer_size = 10
        if len(session.emotion_buffer["facial"]) > max_buffer_size:
            session.emotion_buffer["facial"] = session.emotion_buffer["facial"][-max_buffer_size:]
        
        return await self._fuse_multimodal_state(session)
    
    async def update_voice_state(
        self,
        session_id: str,
        voice_result: VoiceAnalysisResult
    ) -> Optional[MultiModalState]:
        """
        更新语音情绪状态
        
        Args:
            session_id: 会话ID
            voice_result: 语音分析结果
            
        Returns:
            融合后的多模态状态
        """
        session = await self.get_session(session_id)
        if not session:
            return None
        
        session.emotion_buffer["voice"].append(voice_result)
        
        max_buffer_size = 5
        if len(session.emotion_buffer["voice"]) > max_buffer_size:
            session.emotion_buffer["voice"] = session.emotion_buffer["voice"][-max_buffer_size:]
        
        return await self._fuse_multimodal_state(session)
    
    async def _fuse_multimodal_state(self, session: SessionData) -> MultiModalState:
        """
        融合多模态状态
        
        策略：
        - 面部表情权重较高（0.6），因为更能反映专注度和困惑度
        - 语音情绪权重较低（0.4），补充情绪信息
        """
        now = datetime.now()
        
        facial_results = session.emotion_buffer["facial"]
        voice_results = session.emotion_buffer["voice"]
        
        facial = facial_results[-1] if facial_results else None
        voice = voice_results[-1] if voice_results else None
        
        focus_score = 0.5
        confusion_score = 0.0
        engagement_score = 0.5
        learning_state = LearningState.FOCUSED
        dominant_emotion = EmotionType.NEUTRAL
        
        if facial:
            focus_score = facial.focus_score
            confusion_score = facial.confusion_score
            engagement_score = facial.engagement_score
            
            if facial.primary_emotion:
                dominant_emotion = facial.primary_emotion
        
        if voice and voice.voice_detected:
            voice_emotion_map = {
                "happy": EmotionType.HAPPY,
                "sad": EmotionType.SAD,
                "angry": EmotionType.ANGRY,
                "fear": EmotionType.FEAR,
                "neutral": EmotionType.NEUTRAL,
                "calm": EmotionType.NEUTRAL,
                "disgust": EmotionType.DISGUST,
                "surprise": EmotionType.SURPRISE
            }
            
            if facial:
                if voice.primary_emotion in ["happy", "excited"]:
                    engagement_score = min(1.0, engagement_score * 0.7 + 0.8 * 0.3)
                elif voice.primary_emotion in ["sad", "fear", "angry"]:
                    confusion_score = min(1.0, confusion_score * 0.8 + 0.6 * 0.2)
        
        if confusion_score > settings.CONFUSION_THRESHOLD:
            learning_state = LearningState.CONFUSED
        elif focus_score > settings.FOCUS_THRESHOLD:
            learning_state = LearningState.FOCUSED
        elif engagement_score > 0.7:
            learning_state = LearningState.EXCITED
        elif engagement_score < 0.3:
            learning_state = LearningState.BORED
        else:
            learning_state = LearningState.UNDERSTANDING
        
        state = MultiModalState(
            timestamp=now,
            facial=facial,
            voice=voice,
            overall_focus=focus_score,
            overall_confusion=confusion_score,
            overall_engagement=engagement_score,
            learning_state=learning_state,
            dominant_emotion=dominant_emotion
        )
        
        session.multimodal_state = state
        session.emotion_history.append(state)
        
        max_history = 100
        if len(session.emotion_history) > max_history:
            session.emotion_history = session.emotion_history[-max_history:]
        
        return state
    
    async def add_chat_message(
        self,
        session_id: str,
        message: ChatMessage
    ) -> bool:
        """
        添加聊天消息到会话历史
        
        Args:
            session_id: 会话ID
            message: 聊天消息
            
        Returns:
            bool: 是否成功
        """
        session = await self.get_session(session_id)
        if not session:
            return False
        
        session.chat_history.append(message)
        
        max_history = 50
        if len(session.chat_history) > max_history:
            session.chat_history = session.chat_history[-max_history:]
        
        return True
    
    async def get_current_state(self, session_id: str) -> Optional[MultiModalState]:
        """获取当前多模态状态"""
        session = await self.get_session(session_id)
        if not session:
            return None
        
        return session.multimodal_state
    
    async def get_chat_history(self, session_id: str) -> list:
        """获取聊天历史"""
        session = await self.get_session(session_id)
        if not session:
            return []
        
        return session.chat_history
    
    async def get_emotion_stats(self, session_id: str) -> Dict[str, Any]:
        """
        获取情绪统计信息
        
        Returns:
            Dict: 包含专注度、困惑度等的统计信息
        """
        session = await self.get_session(session_id)
        if not session or not session.emotion_history:
            return {}
        
        history = session.emotion_history
        recent = history[-20:] if len(history) > 20 else history
        
        focus_values = [s.overall_focus for s in recent]
        confusion_values = [s.overall_confusion for s in recent]
        engagement_values = [s.overall_engagement for s in recent]
        
        state_counts = defaultdict(int)
        for s in recent:
            state_counts[s.learning_state.value] += 1
        
        return {
            "focus": {
                "average": sum(focus_values) / len(focus_values),
                "min": min(focus_values),
                "max": max(focus_values),
                "trend": self._calculate_trend(focus_values)
            },
            "confusion": {
                "average": sum(confusion_values) / len(confusion_values),
                "min": min(confusion_values),
                "max": max(confusion_values),
                "trend": self._calculate_trend(confusion_values)
            },
            "engagement": {
                "average": sum(engagement_values) / len(engagement_values),
                "min": min(engagement_values),
                "max": max(engagement_values),
                "trend": self._calculate_trend(engagement_values)
            },
            "learning_state_distribution": dict(state_counts),
            "history_length": len(history)
        }
    
    def _calculate_trend(self, values: list) -> str:
        """计算趋势"""
        if len(values) < 3:
            return "stable"
        
        first_half = values[:len(values)//2]
        second_half = values[len(values)//2:]
        
        first_avg = sum(first_half) / len(first_half)
        second_avg = sum(second_half) / len(second_half)
        
        diff = second_avg - first_avg
        
        if abs(diff) < 0.05:
            return "stable"
        elif diff > 0:
            return "rising"
        else:
            return "falling"
    
    async def end_session(self, session_id: str) -> bool:
        """结束会话"""
        session = await self.get_session(session_id)
        if not session:
            return False
        
        session.is_active = False
        
        async with self._lock:
            if session_id in self._sessions:
                del self._sessions[session_id]
        
        return True
    
    async def get_all_sessions(self) -> Dict[str, SessionData]:
        """获取所有会话（用于调试）"""
        async with self._lock:
            return dict(self._sessions)


session_manager = SessionManager()
