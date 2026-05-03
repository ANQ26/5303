"""
语音情绪识别模块
Voice Emotion Recognition Module
"""

import asyncio
import base64
import io
import wave
import struct
from collections import deque
from typing import Optional, Dict, List, Tuple
from datetime import datetime
from dataclasses import dataclass

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False

try:
    import librosa
    HAS_LIBROSA = True
except ImportError:
    HAS_LIBROSA = False

from backend.app.config import settings
from backend.app.models import (
    VoiceEmotion,
    VoiceAnalysisResult
)


@dataclass
class AudioConfig:
    """音频配置"""
    sample_rate: int = 16000
    n_mfcc: int = 13
    n_fft: int = 2048
    hop_length: int = 512
    frame_duration_ms: int = 25
    min_duration_sec: float = 0.5


class VoiceEmotionAnalyzer:
    """
    语音情绪分析器
    基于音频特征分析说话者的情绪状态
    """
    
    def __init__(self):
        self.config = AudioConfig()
        self._initialized = False
        
        self.emotion_history = deque(maxlen=settings.EMOTION_HISTORY_WINDOW)
        self.audio_buffer = bytes()
        self._vad_energy_threshold = 0.02
        
        self._emotion_mappings = self._init_emotion_mappings()
    
    def _init_emotion_mappings(self) -> Dict[str, Dict]:
        """初始化情绪映射配置"""
        return {
            VoiceEmotion.HAPPY: {
                "pitch_range": (0.4, 1.0),
                "speech_rate": (0.6, 1.0),
                "intensity": (0.5, 1.0),
                "jitter": (0.0, 0.05)
            },
            VoiceEmotion.SAD: {
                "pitch_range": (0.0, 0.4),
                "speech_rate": (0.0, 0.4),
                "intensity": (0.0, 0.4),
                "jitter": (0.05, 1.0)
            },
            VoiceEmotion.ANGRY: {
                "pitch_range": (0.5, 1.0),
                "speech_rate": (0.6, 1.0),
                "intensity": (0.7, 1.0),
                "jitter": (0.0, 0.1)
            },
            VoiceEmotion.FEAR: {
                "pitch_range": (0.5, 1.0),
                "speech_rate": (0.4, 0.8),
                "intensity": (0.2, 0.6),
                "jitter": (0.05, 1.0)
            },
            VoiceEmotion.NEUTRAL: {
                "pitch_range": (0.3, 0.6),
                "speech_rate": (0.3, 0.7),
                "intensity": (0.3, 0.7),
                "jitter": (0.0, 0.05)
            },
            VoiceEmotion.CALM: {
                "pitch_range": (0.2, 0.5),
                "speech_rate": (0.2, 0.5),
                "intensity": (0.2, 0.5),
                "jitter": (0.0, 0.03)
            },
            VoiceEmotion.DISGUST: {
                "pitch_range": (0.3, 0.7),
                "speech_rate": (0.3, 0.6),
                "intensity": (0.3, 0.6),
                "jitter": (0.03, 0.1)
            },
            VoiceEmotion.SURPRISE: {
                "pitch_range": (0.6, 1.0),
                "speech_rate": (0.5, 1.0),
                "intensity": (0.4, 0.8),
                "jitter": (0.0, 0.05)
            }
        }
    
    def initialize(self) -> bool:
        """初始化语音分析器"""
        if self._initialized:
            return True
        
        if not HAS_NUMPY:
            raise ImportError("NumPy未安装")
        
        if not HAS_LIBROSA:
            print("警告: librosa未安装，部分音频特征提取功能不可用")
        
        self._initialized = True
        return True
    
    def _decode_audio_data(self, audio_data: bytes) -> Tuple[np.ndarray, int]:
        """
        解码音频数据
        支持WAV格式和原始PCM数据
        """
        try:
            wave_file = io.BytesIO(audio_data)
            with wave.open(wave_file, 'rb') as wf:
                n_channels = wf.getnchannels()
                sample_width = wf.getsampwidth()
                sample_rate = wf.getframerate()
                n_frames = wf.getnframes()
                
                frames = wf.readframes(n_frames)
                
                if sample_width == 2:
                    audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32)
                    audio = audio / 32768.0
                elif sample_width == 4:
                    audio = np.frombuffer(frames, dtype=np.int32).astype(np.float32)
                    audio = audio / 2147483648.0
                else:
                    audio = np.frombuffer(frames, dtype=np.uint8).astype(np.float32)
                    audio = (audio - 128) / 128.0
                
                if n_channels > 1:
                    audio = audio.reshape(-1, n_channels).mean(axis=1)
                
                return audio, sample_rate
                
        except (wave.Error, EOFError):
            try:
                audio = np.frombuffer(audio_data, dtype=np.int16).astype(np.float32)
                audio = audio / 32768.0
                return audio, 16000
            except:
                try:
                    audio = np.frombuffer(audio_data, dtype=np.float32)
                    return audio, 16000
                except:
                    raise ValueError("无法解析音频数据格式")
    
    def _resample_audio(self, audio: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
        """重采样音频"""
        if orig_sr == target_sr:
            return audio
        
        if HAS_LIBROSA:
            return librosa.resample(audio, orig_sr=orig_sr, target_sr=target_sr)
        else:
            ratio = target_sr / orig_sr
            n_samples = int(len(audio) * ratio)
            indices = np.round(np.arange(n_samples) / ratio).astype(int)
            indices = np.clip(indices, 0, len(audio) - 1)
            return audio[indices]
    
    def _detect_voice_activity(self, audio: np.ndarray, sample_rate: int) -> Tuple[bool, float]:
        """
        检测音频中是否有语音
        基于能量阈值
        """
        frame_size = int(sample_rate * 0.02)
        hop_size = int(sample_rate * 0.01)
        
        if len(audio) < frame_size:
            return False, 0.0
        
        energies = []
        for i in range(0, len(audio) - frame_size, hop_size):
            frame = audio[i:i + frame_size]
            energy = np.sqrt(np.mean(frame ** 2))
            energies.append(energy)
        
        if not energies:
            return False, 0.0
        
        avg_energy = np.mean(energies)
        max_energy = np.max(energies)
        
        is_voice = max_energy > self._vad_energy_threshold
        
        return is_voice, avg_energy
    
    def _extract_pitch_features(self, audio: np.ndarray, sample_rate: int) -> Dict[str, float]:
        """
        提取基频特征
        """
        features = {
            "pitch_mean": 0.0,
            "pitch_std": 0.0,
            "pitch_min": 0.0,
            "pitch_max": 0.0,
            "pitch_range": 0.0
        }
        
        if HAS_LIBROSA and len(audio) > 0:
            try:
                f0, voiced_flag, _ = librosa.pyin(
                    audio,
                    fmin=librosa.note_to_hz('C2'),
                    fmax=librosa.note_to_hz('C7'),
                    sr=sample_rate
                )
                
                voiced_f0 = f0[voiced_flag]
                if len(voiced_f0) > 0:
                    features["pitch_mean"] = float(np.mean(voiced_f0))
                    features["pitch_std"] = float(np.std(voiced_f0))
                    features["pitch_min"] = float(np.min(voiced_f0))
                    features["pitch_max"] = float(np.max(voiced_f0))
                    features["pitch_range"] = features["pitch_max"] - features["pitch_min"]
                    
            except Exception as e:
                print(f"基频提取错误: {e}")
        
        if features["pitch_mean"] == 0:
            features["pitch_mean"] = 150.0
            features["pitch_std"] = 20.0
        
        return features
    
    def _extract_intensity_features(self, audio: np.ndarray, sample_rate: int) -> Dict[str, float]:
        """
        提取强度/音量特征
        """
        features = {
            "intensity_mean": 0.0,
            "intensity_std": 0.0,
            "intensity_max": 0.0
        }
        
        if len(audio) == 0:
            return features
        
        frame_size = int(sample_rate * 0.02)
        hop_size = int(sample_rate * 0.01)
        
        rms_values = []
        for i in range(0, len(audio) - frame_size, hop_size):
            frame = audio[i:i + frame_size]
            rms = np.sqrt(np.mean(frame ** 2))
            rms_values.append(rms)
        
        if rms_values:
            features["intensity_mean"] = float(np.mean(rms_values))
            features["intensity_std"] = float(np.std(rms_values))
            features["intensity_max"] = float(np.max(rms_values))
        
        return features
    
    def _extract_speech_rate(self, audio: np.ndarray, sample_rate: int) -> float:
        """
        估计语速 (音节/秒)
        """
        if len(audio) == 0:
            return 0.0
        
        if HAS_LIBROSA:
            try:
                onset_env = librosa.onset.onset_strength(y=audio, sr=sample_rate)
                onsets = librosa.onset.onset_detect(
                    onset_envelope=onset_env,
                    sr=sample_rate,
                    units='time'
                )
                
                duration = len(audio) / sample_rate
                if duration > 0:
                    return len(onsets) / duration
            except:
                pass
        
        duration = len(audio) / sample_rate
        if duration == 0:
            return 0.0
        
        zero_crossings = np.where(np.diff(np.signbit(audio)))[0]
        zcr = len(zero_crossings) / duration
        
        estimated_rate = 3.0 + (zcr - 100) * 0.01
        return max(1.0, min(10.0, estimated_rate))
    
    def _extract_mfcc_features(self, audio: np.ndarray, sample_rate: int) -> Dict[str, float]:
        """
        提取MFCC特征
        """
        features = {}
        
        if HAS_LIBROSA and len(audio) > 0:
            try:
                mfccs = librosa.feature.mfcc(
                    y=audio,
                    sr=sample_rate,
                    n_mfcc=self.config.n_mfcc
                )
                
                for i in range(mfccs.shape[0]):
                    features[f"mfcc_{i}_mean"] = float(np.mean(mfccs[i]))
                    features[f"mfcc_{i}_std"] = float(np.std(mfccs[i]))
                    
            except Exception as e:
                print(f"MFCC提取错误: {e}")
        
        return features
    
    def _normalize_features(self, features: Dict) -> Dict:
        """
        归一化特征值到0-1范围
        """
        normalized = {}
        
        pitch_mean = features.get("pitch_mean", 150.0)
        normalized["pitch"] = min(1.0, max(0.0, (pitch_mean - 80.0) / 320.0))
        
        pitch_std = features.get("pitch_std", 20.0)
        normalized["pitch_variability"] = min(1.0, max(0.0, pitch_std / 50.0))
        
        intensity = features.get("intensity_mean", 0.1)
        normalized["intensity"] = min(1.0, max(0.0, intensity * 5.0))
        
        speech_rate = features.get("speech_rate", 3.0)
        normalized["speech_rate"] = min(1.0, max(0.0, (speech_rate - 1.0) / 8.0))
        
        return normalized
    
    def _calculate_emotion_scores(
        self,
        normalized_features: Dict
    ) -> Dict[VoiceEmotion, float]:
        """
        基于归一化特征计算各情绪的置信度
        """
        scores = {}
        
        pitch = normalized_features.get("pitch", 0.5)
        intensity = normalized_features.get("intensity", 0.5)
        speech_rate = normalized_features.get("speech_rate", 0.5)
        pitch_var = normalized_features.get("pitch_variability", 0.5)
        
        happy_score = (
            pitch * 0.3 +
            intensity * 0.25 +
            speech_rate * 0.3 +
            (1 - pitch_var) * 0.15
        )
        scores[VoiceEmotion.HAPPY] = happy_score
        
        sad_score = (
            (1 - pitch) * 0.35 +
            (1 - intensity) * 0.25 +
            (1 - speech_rate) * 0.25 +
            pitch_var * 0.15
        )
        scores[VoiceEmotion.SAD] = sad_score
        
        angry_score = (
            pitch * 0.2 +
            intensity * 0.4 +
            speech_rate * 0.3 +
            pitch_var * 0.1
        )
        scores[VoiceEmotion.ANGRY] = angry_score
        
        fear_score = (
            pitch * 0.3 +
            (1 - intensity) * 0.2 +
            speech_rate * 0.2 +
            pitch_var * 0.3
        )
        scores[VoiceEmotion.FEAR] = fear_score
        
        neutral_score = 1.0 - (
            max(pitch, 1 - pitch) * 0.3 +
            max(intensity, 1 - intensity) * 0.2 +
            max(speech_rate, 1 - speech_rate) * 0.3
        )
        scores[VoiceEmotion.NEUTRAL] = max(0.3, neutral_score)
        
        calm_score = (
            (1 - pitch) * 0.25 +
            (1 - intensity) * 0.35 +
            (1 - speech_rate) * 0.3 +
            (1 - pitch_var) * 0.1
        )
        scores[VoiceEmotion.CALM] = calm_score
        
        disgust_score = (
            max(0.0, pitch - 0.3) * 0.2 +
            intensity * 0.3 +
            max(0.0, 0.7 - speech_rate) * 0.2 +
            pitch_var * 0.3
        )
        scores[VoiceEmotion.DISGUST] = disgust_score
        
        surprise_score = (
            pitch * 0.4 +
            intensity * 0.2 +
            speech_rate * 0.3 +
            (1 - pitch_var) * 0.1
        )
        scores[VoiceEmotion.SURPRISE] = surprise_score
        
        total = sum(scores.values())
        if total > 0:
            scores = {k: v / total for k, v in scores.items()}
        
        return scores
    
    def _smooth_emotion_scores(
        self,
        current_scores: Dict[VoiceEmotion, float]
    ) -> Dict[VoiceEmotion, float]:
        """平滑历史情绪数据"""
        if len(self.emotion_history) < 2:
            self.emotion_history.append(current_scores)
            return current_scores
        
        self.emotion_history.append(current_scores)
        
        recent_history = list(self.emotion_history)[-3:]
        
        smoothed = {}
        for emotion in VoiceEmotion:
            values = [hist.get(emotion, 0.0) for hist in recent_history]
            weights = [0.2, 0.3, 0.5]
            
            if len(values) < len(weights):
                weights = weights[-len(values):]
            
            weighted_sum = sum(v * w for v, w in zip(values, weights))
            smoothed[emotion] = weighted_sum
        
        return smoothed
    
    def analyze_audio(self, audio_data: bytes) -> VoiceAnalysisResult:
        """
        分析音频数据
        
        Args:
            audio_data: 音频字节数据 (WAV格式或原始PCM)
            
        Returns:
            VoiceAnalysisResult: 语音情绪分析结果
        """
        result = VoiceAnalysisResult(
            timestamp=datetime.now(),
            voice_detected=False,
            confidence=0.5,
            audio_duration=0.0
        )
        
        if not self._initialized and not self.initialize():
            return result
        
        try:
            audio, sample_rate = self._decode_audio_data(audio_data)
            
            audio = self._resample_audio(audio, sample_rate, self.config.sample_rate)
            sample_rate = self.config.sample_rate
            
            duration = len(audio) / sample_rate
            result.audio_duration = duration
            
            if duration < self.config.min_duration_sec:
                return result
            
            has_voice, avg_energy = self._detect_voice_activity(audio, sample_rate)
            result.voice_detected = has_voice
            
            if not has_voice:
                return result
            
            pitch_features = self._extract_pitch_features(audio, sample_rate)
            intensity_features = self._extract_intensity_features(audio, sample_rate)
            speech_rate = self._extract_speech_rate(audio, sample_rate)
            mfcc_features = self._extract_mfcc_features(audio, sample_rate)
            
            result.pitch_mean = pitch_features.get("pitch_mean")
            result.pitch_std = pitch_features.get("pitch_std")
            result.speech_rate = speech_rate
            result.intensity_mean = intensity_features.get("intensity_mean")
            
            all_features = {
                **pitch_features,
                **intensity_features,
                "speech_rate": speech_rate,
                **mfcc_features
            }
            
            normalized = self._normalize_features(all_features)
            emotion_scores = self._calculate_emotion_scores(normalized)
            smoothed_scores = self._smooth_emotion_scores(emotion_scores)
            
            result.emotion_scores = smoothed_scores
            
            primary_emotion = max(smoothed_scores.items(), key=lambda x: x[1])[0]
            result.primary_emotion = primary_emotion
            
            max_score = smoothed_scores[primary_emotion]
            result.confidence = min(1.0, max_score * 1.5)
            
            return result
            
        except Exception as e:
            print(f"音频分析错误: {e}")
            return result
    
    def analyze_base64_audio(self, base64_str: str) -> VoiceAnalysisResult:
        """分析base64编码的音频"""
        try:
            if "," in base64_str:
                base64_str = base64_str.split(",")[1]
            
            audio_data = base64.b64decode(base64_str)
            return self.analyze_audio(audio_data)
        except Exception as e:
            print(f"Base64音频解码错误: {e}")
            return VoiceAnalysisResult(timestamp=datetime.now(), voice_detected=False)
    
    def reset_history(self):
        """重置历史记录"""
        self.emotion_history.clear()
        self.audio_buffer = bytes()


voice_emotion_analyzer = VoiceEmotionAnalyzer()
