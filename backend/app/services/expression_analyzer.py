"""
表情识别模块 - 使用MediaPipe进行实时面部表情分析
Facial Expression Recognition Module with MediaPipe
"""

import asyncio
import time
from collections import deque
from typing import Optional, Dict, List, Tuple
from dataclasses import dataclass
from datetime import datetime

try:
    import cv2
    import numpy as np
    HAS_CV = True
except ImportError:
    HAS_CV = False

from backend.app.config import settings
from backend.app.models import (
    EmotionType,
    FacialAnalysisResult,
    MultiModalState,
    LearningState
)


@dataclass
class EmotionWeights:
    """表情权重配置"""
    brow_furrow: float = 1.3
    brow_raise: float = 1.0
    mouth_open: float = 0.8
    mouth_frown: float = 1.2
    mouth_smile: float = 1.0
    eye_widen: float = 0.9
    eye_squint: float = 0.7
    head_tilt: float = 0.5


class ExpressionAnalyzer:
    """
    表情分析器
    基于MediaPipe面部关键点检测，分析：
    1. 专注度 (Focus)
    2. 困惑度 (Confusion)
    3. 参与度 (Engagement)
    4. 基础表情识别
    """
    
    def __init__(self):
        self._initialized = False
        self._mp_face_mesh = None
        self._face_mesh = None
        self._mp_drawing = None
        
        self.emotion_weights = EmotionWeights()
        self.emotion_history = deque(maxlen=settings.EMOTION_HISTORY_WINDOW)
        self.focus_history = deque(maxlen=settings.EMOTION_HISTORY_WINDOW)
        self.confusion_history = deque(maxlen=settings.EMOTION_HISTORY_WINDOW)
        
        self._initialize_landmark_indices()
    
    def _initialize_landmark_indices(self):
        """初始化关键点索引"""
        self.LEFT_EYE_TOP = 386
        self.LEFT_EYE_BOTTOM = 374
        self.RIGHT_EYE_TOP = 159
        self.RIGHT_EYE_BOTTOM = 145
        
        self.LEFT_EYEBROW_INNER = 285
        self.LEFT_EYEBROW_OUTER = 295
        self.RIGHT_EYEBROW_INNER = 55
        self.RIGHT_EYEBROW_OUTER = 65
        
        self.MOUTH_LEFT_CORNER = 61
        self.MOUTH_RIGHT_CORNER = 291
        self.MOUTH_TOP = 13
        self.MOUTH_BOTTOM = 14
        
        self.NOSE_TIP = 1
        self.FOREHEAD = 10
        self.CHIN = 152
        
        self.FACE_TOP = 10
        self.FACE_BOTTOM = 152
        self.FACE_LEFT = 234
        self.FACE_RIGHT = 454
    
    def initialize(self) -> bool:
        """初始化MediaPipe模型"""
        if self._initialized:
            return True
        
        if not HAS_CV:
            raise ImportError("OpenCV或MediaPipe未安装")
        
        try:
            import mediapipe as mp
            self._mp_face_mesh = mp.solutions.face_mesh
            self._mp_drawing = mp.solutions.drawing_utils
            
            self._face_mesh = self._mp_face_mesh.FaceMesh(
                static_image_mode=False,
                max_num_faces=1,
                refine_landmarks=True,
                min_detection_confidence=0.5,
                min_tracking_confidence=0.5
            )
            
            self._initialized = True
            return True
            
        except Exception as e:
            print(f"初始化表情分析器失败: {e}")
            return False
    
    def _get_point(self, landmarks, index: int, width: int, height: int) -> Tuple[int, int]:
        """获取关键点坐标"""
        lm = landmarks[index]
        return (int(lm.x * width), int(lm.y * height))
    
    def _calculate_distance(self, p1: Tuple[int, int], p2: Tuple[int, int]) -> float:
        """计算两点距离"""
        return np.sqrt((p1[0] - p2[0])**2 + (p1[1] - p2[1])**2)
    
    def _calculate_eye_openness(self, landmarks, width: int, height: int) -> float:
        """计算眼睛睁开程度 (0.0-1.0)"""
        left_top = self._get_point(landmarks, self.LEFT_EYE_TOP, width, height)
        left_bottom = self._get_point(landmarks, self.LEFT_EYE_BOTTOM, width, height)
        left_height = self._calculate_distance(left_top, left_bottom)
        
        right_top = self._get_point(landmarks, self.RIGHT_EYE_TOP, width, height)
        right_bottom = self._get_point(landmarks, self.RIGHT_EYE_BOTTOM, width, height)
        right_height = self._calculate_distance(right_top, right_bottom)
        
        left_corner = self._get_point(landmarks, 33, width, height)
        right_corner = self._get_point(landmarks, 263, width, height)
        eye_width = self._calculate_distance(left_corner, right_corner)
        
        if eye_width < 1:
            return 0.5
        
        avg_eye_height = (left_height + right_height) / 2
        openness = min(1.0, avg_eye_height / (eye_width * 0.4))
        
        return openness
    
    def _calculate_brow_position(self, landmarks, width: int, height: int) -> Dict[str, float]:
        """计算眉毛位置"""
        left_eyebrow = self._get_point(landmarks, self.LEFT_EYEBROW_INNER, width, height)
        right_eyebrow = self._get_point(landmarks, self.RIGHT_EYEBROW_INNER, width, height)
        
        left_eye_top = self._get_point(landmarks, self.LEFT_EYE_TOP, width, height)
        right_eye_top = self._get_point(landmarks, self.RIGHT_EYE_TOP, width, height)
        
        brow_eye_dist_left = left_eye_top[1] - left_eyebrow[1]
        brow_eye_dist_right = right_eye_top[1] - right_eyebrow[1]
        
        avg_brow_eye_dist = (brow_eye_dist_left + brow_eye_dist_right) / 2
        
        face_top = self._get_point(landmarks, self.FACE_TOP, width, height)
        eye_y = (left_eye_top[1] + right_eye_top[1]) / 2
        face_height_half = (eye_y - face_top[1])
        
        if face_height_half <= 0:
            return {"brow_raise": 0.5, "brow_furrow": 0.0}
        
        normalized_height = avg_brow_eye_dist / face_height_half
        
        brow_raise = max(0.0, min(1.0, (normalized_height - 0.1) * 5))
        brow_furrow = max(0.0, min(1.0, (0.2 - normalized_height) * 5))
        
        return {
            "brow_raise": brow_raise,
            "brow_furrow": brow_furrow
        }
    
    def _calculate_mouth_state(self, landmarks, width: int, height: int) -> Dict[str, float]:
        """计算嘴巴状态"""
        mouth_top = self._get_point(landmarks, self.MOUTH_TOP, width, height)
        mouth_bottom = self._get_point(landmarks, self.MOUTH_BOTTOM, width, height)
        mouth_left = self._get_point(landmarks, self.MOUTH_LEFT_CORNER, width, height)
        mouth_right = self._get_point(landmarks, self.MOUTH_RIGHT_CORNER, width, height)
        
        mouth_height = self._calculate_distance(mouth_top, mouth_bottom)
        mouth_width = self._calculate_distance(mouth_left, mouth_right)
        
        mouth_open = 0.0
        if mouth_width > 0:
            mouth_open = min(1.0, mouth_height / (mouth_width * 0.6))
        
        face_left = self._get_point(landmarks, self.FACE_LEFT, width, height)
        face_right = self._get_point(landmarks, self.FACE_RIGHT, width, height)
        face_width = self._calculate_distance(face_left, face_right)
        
        mid_y = (mouth_left[1] + mouth_right[1]) / 2
        corner_diff = mouth_right[1] - mouth_left[1]
        
        smile_intensity = 0.0
        frown_intensity = 0.0
        
        if face_width > 0:
            normalized_corner_diff = corner_diff / face_width
            
            if normalized_corner_diff < -0.01:
                smile_intensity = min(1.0, abs(normalized_corner_diff) * 10)
            elif normalized_corner_diff > 0.01:
                frown_intensity = min(1.0, abs(normalized_corner_diff) * 10)
        
        return {
            "mouth_open": mouth_open,
            "smile_intensity": smile_intensity,
            "frown_intensity": frown_intensity
        }
    
    def _calculate_head_pose(self, landmarks, width: int, height: int) -> Dict[str, float]:
        """计算头部姿态"""
        nose_tip = self._get_point(landmarks, self.NOSE_TIP, width, height)
        face_left = self._get_point(landmarks, self.FACE_LEFT, width, height)
        face_right = self._get_point(landmarks, self.FACE_RIGHT, width, height)
        face_top = self._get_point(landmarks, self.FACE_TOP, width, height)
        face_bottom = self._get_point(landmarks, self.FACE_BOTTOM, width, height)
        
        face_mid_x = (face_left[0] + face_right[0]) / 2
        face_mid_y = (face_top[1] + face_bottom[1]) / 2
        face_width = self._calculate_distance(face_left, face_right)
        face_height = self._calculate_distance(face_top, face_bottom)
        
        yaw = 0.0
        pitch = 0.0
        roll = 0.0
        
        if face_width > 0:
            nose_offset_x = nose_tip[0] - face_mid_x
            yaw = nose_offset_x / face_width
            yaw = max(-1.0, min(1.0, yaw * 2))
        
        if face_height > 0:
            nose_offset_y = nose_tip[1] - face_mid_y
            pitch = nose_offset_y / face_height
            pitch = max(-1.0, min(1.0, pitch * 2))
        
        return {
            "yaw": yaw,
            "pitch": pitch,
            "roll": roll
        }
    
    def _analyze_emotions(
        self,
        eye_openness: float,
        brow_state: Dict[str, float],
        mouth_state: Dict[str, float],
        head_pose: Dict[str, float]
    ) -> Dict[EmotionType, float]:
        """
        分析情绪类型和强度
        返回各情绪的置信度分数
        """
        emotions = {
            EmotionType.HAPPY: 0.0,
            EmotionType.SAD: 0.0,
            EmotionType.ANGRY: 0.0,
            EmotionType.FEAR: 0.0,
            EmotionType.SURPRISE: 0.0,
            EmotionType.DISGUST: 0.0,
            EmotionType.NEUTRAL: 0.5,
            EmotionType.CONFUSED: 0.0,
            EmotionType.FOCUSED: 0.0,
            EmotionType.BORED: 0.0
        }
        
        brow_furrow = brow_state.get("brow_furrow", 0.0)
        brow_raise = brow_state.get("brow_raise", 0.0)
        
        mouth_open = mouth_state.get("mouth_open", 0.0)
        smile = mouth_state.get("smile_intensity", 0.0)
        frown = mouth_state.get("frown_intensity", 0.0)
        
        emotions[EmotionType.HAPPY] = smile * 0.8 + (mouth_open * 0.3)
        emotions[EmotionType.SAD] = frown * 0.6 + (brow_furrow * 0.3)
        emotions[EmotionType.ANGRY] = brow_furrow * 0.7 + frown * 0.4
        emotions[EmotionType.FEAR] = brow_raise * 0.5 + mouth_open * 0.5
        emotions[EmotionType.SURPRISE] = brow_raise * 0.6 + mouth_open * 0.8
        emotions[EmotionType.DISGUST] = brow_furrow * 0.4 + frown * 0.3
        
        confusion_signals = (
            brow_furrow * 0.5 +
            abs(head_pose.get("yaw", 0.0)) * 0.3 +
            (1 - eye_openness if eye_openness > 0.3 else 0.2)
        )
        emotions[EmotionType.CONFUSED] = min(1.0, confusion_signals)
        
        if mouth_open < 0.3:
            side_look = abs(head_pose.get("yaw", 0.0))
            focused = (
                min(1.0, eye_openness * 0.6) +
                (1 - side_look) * 0.4
            )
            emotions[EmotionType.FOCUSED] = focused
        
        if eye_openness < 0.3:
            side_look = abs(head_pose.get("yaw", 0.0))
            emotions[EmotionType.BORED] = (
                (1 - eye_openness) * 0.6 +
                side_look * 0.4
            )
        
        max_emotion = max(emotions.values())
        if max_emotion < 0.3:
            emotions[EmotionType.NEUTRAL] = 0.7
        else:
            emotions[EmotionType.NEUTRAL] = max(0.0, 1.0 - max_emotion * 0.5)
        
        return emotions
    
    def _calculate_focus_score(
        self,
        eye_openness: float,
        head_pose: Dict[str, float],
        emotions: Dict[EmotionType, float]
    ) -> float:
        """
        计算专注度分数 (0.0-1.0)
        基于：眼睛睁开程度、头部正前方、专注表情
        """
        eye_factor = min(1.0, eye_openness * 1.5)
        
        yaw = abs(head_pose.get("yaw", 0.0))
        pitch = abs(head_pose.get("pitch", 0.0))
        head_factor = max(0.0, 1.0 - (yaw + pitch) * 0.8)
        
        focused_emotion = emotions.get(EmotionType.FOCUSED, 0.0)
        bored_emotion = emotions.get(EmotionType.BORED, 0.0)
        emotion_factor = (focused_emotion * 0.8 + 0.3) - (bored_emotion * 0.6)
        
        raw_score = (
            eye_factor * 0.4 +
            head_factor * 0.35 +
            emotion_factor * 0.25
        )
        
        score = max(0.0, min(1.0, raw_score))
        
        if len(self.focus_history) > 5:
            recent = list(self.focus_history)[-5:]
            score = score * 0.6 + (sum(recent) / len(recent)) * 0.4
        
        return score
    
    def _calculate_confusion_score(
        self,
        brow_state: Dict[str, float],
        mouth_state: Dict[str, float],
        emotions: Dict[EmotionType, float]
    ) -> float:
        """
        计算困惑度分数 (0.0-1.0)
        基于：皱眉、嘴部状态、困惑表情
        """
        brow_furrow = brow_state.get("brow_furrow", 0.0)
        mouth_open = mouth_state.get("mouth_open", 0.0)
        
        brow_factor = brow_furrow
        
        mouth_confusion = min(1.0, mouth_open * 0.5)
        
        confused_emotion = emotions.get(EmotionType.CONFUSED, 0.0)
        
        raw_score = (
            brow_factor * 0.4 +
            mouth_confusion * 0.2 +
            confused_emotion * 0.4
        )
        
        score = max(0.0, min(1.0, raw_score))
        
        return score
    
    def _calculate_engagement_score(
        self,
        focus: float,
        confusion: float,
        emotions: Dict[EmotionType, float]
    ) -> float:
        """
        计算参与度分数 (0.0-1.0)
        结合专注度和积极情绪
        """
        happy = emotions.get(EmotionType.HAPPY, 0.0)
        neutral = emotions.get(EmotionType.NEUTRAL, 0.0)
        bored = emotions.get(EmotionType.BORED, 0.0)
        
        positive_factor = (happy * 0.8 + neutral * 0.3)
        negative_factor = bored * 0.5
        
        if confusion > 0.3 and confusion < 0.7:
            confusion_engagement = confusion * 0.3
        else:
            confusion_engagement = 0.0
        
        raw_score = (
            focus * 0.5 +
            positive_factor * 0.3 +
            confusion_engagement * 0.1
        ) - negative_factor * 0.2
        
        score = max(0.0, min(1.0, raw_score))
        
        return score
    
    def _smooth_emotion_history(
        self,
        current_emotions: Dict[EmotionType, float]
    ) -> Dict[EmotionType, float]:
        """平滑历史情绪数据"""
        if len(self.emotion_history) < 3:
            self.emotion_history.append(current_emotions)
            return current_emotions
        
        self.emotion_history.append(current_emotions)
        
        smoothed = {}
        for emotion in EmotionType:
            values = [hist.get(emotion, 0.0) for hist in list(self.emotion_history)[-3:]]
            if values:
                smoothed[emotion] = sum(values) / len(values)
            else:
                smoothed[emotion] = 0.0
        
        return smoothed
    
    def analyze_frame(self, frame_data: bytes, width: int = 640, height: int = 480) -> FacialAnalysisResult:
        """
        分析单帧图像
        
        Args:
            frame_data: 图像字节数据 (JPEG/PNG或原始RGB)
            width: 图像宽度
            height: 图像高度
            
        Returns:
            FacialAnalysisResult: 表情分析结果
        """
        result = FacialAnalysisResult(
            timestamp=datetime.now(),
            face_detected=False,
            focus_score=0.5,
            confusion_score=0.0,
            engagement_score=0.5,
            frame_width=width,
            frame_height=height
        )
        
        if not self._initialized and not self.initialize():
            return result
        
        try:
            nparr = np.frombuffer(frame_data, np.uint8)
            image = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            
            if image is None:
                if len(frame_data) == width * height * 3:
                    image = np.frombuffer(frame_data, np.uint8).reshape((height, width, 3))
                else:
                    return result
            
            rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            
            results = self._face_mesh.process(rgb_image)
            
            if not results.multi_face_landmarks:
                return result
            
            face_landmarks = results.multi_face_landmarks[0]
            landmarks = face_landmarks.landmark
            h, w, _ = image.shape
            
            result.face_detected = True
            result.frame_width = w
            result.frame_height = h
            
            eye_openness = self._calculate_eye_openness(landmarks, w, h)
            brow_state = self._calculate_brow_position(landmarks, w, h)
            mouth_state = self._calculate_mouth_state(landmarks, w, h)
            head_pose = self._calculate_head_pose(landmarks, w, h)
            
            result.head_pose = head_pose
            result.eye_openness = eye_openness
            
            emotions = self._analyze_emotions(eye_openness, brow_state, mouth_state, head_pose)
            smoothed_emotions = self._smooth_emotion_history(emotions)
            
            primary_emotion = max(smoothed_emotions.items(), key=lambda x: x[1])[0]
            result.primary_emotion = primary_emotion
            result.emotion_scores = smoothed_emotions
            
            focus_score = self._calculate_focus_score(eye_openness, head_pose, smoothed_emotions)
            self.focus_history.append(focus_score)
            result.focus_score = focus_score
            
            confusion_score = self._calculate_confusion_score(brow_state, mouth_state, smoothed_emotions)
            self.confusion_history.append(confusion_score)
            result.confusion_score = confusion_score
            
            engagement_score = self._calculate_engagement_score(focus_score, confusion_score, smoothed_emotions)
            result.engagement_score = engagement_score
            
            return result
            
        except Exception as e:
            print(f"帧分析错误: {e}")
            return result
    
    def analyze_base64_frame(self, base64_str: str) -> FacialAnalysisResult:
        """分析base64编码的图像帧"""
        import base64
        
        try:
            if "," in base64_str:
                base64_str = base64_str.split(",")[1]
            
            frame_data = base64.b64decode(base64_str)
            return self.analyze_frame(frame_data)
        except Exception as e:
            print(f"Base64解码错误: {e}")
            return FacialAnalysisResult(timestamp=datetime.now(), face_detected=False)
    
    def get_learning_state(self, facial_result: FacialAnalysisResult) -> LearningState:
        """根据面部分析结果推断学习状态"""
        focus = facial_result.focus_score
        confusion = facial_result.confusion_score
        engagement = facial_result.engagement_score
        
        primary = facial_result.primary_emotion
        
        if primary == EmotionType.HAPPY or (focus > 0.6 and confusion < 0.3):
            return LearningState.EXCITED
        
        if confusion > settings.CONFUSION_THRESHOLD:
            return LearningState.CONFUSED
        
        if primary == EmotionType.FRUSTATED or (confusion > 0.6 and focus > 0.5):
            return LearningState.FRUSTRATED
        
        if primary == EmotionType.BORED or focus < 0.3:
            return LearningState.BORED
        
        if primary == EmotionType.CONFUSED:
            return LearningState.CONFUSED
        
        if focus > settings.FOCUS_THRESHOLD and engagement > 0.5:
            return LearningState.FOCUSED
        
        return LearningState.UNDERSTANDING
    
    def reset_history(self):
        """重置历史记录"""
        self.emotion_history.clear()
        self.focus_history.clear()
        self.confusion_history.clear()


expression_analyzer = ExpressionAnalyzer()
