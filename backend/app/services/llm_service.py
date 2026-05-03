"""
大语言模型服务与个性化教学策略引擎
LLM Service and Adaptive Pedagogy Engine
"""

import asyncio
from datetime import datetime
from typing import Optional, List, Dict, Any
from collections import deque
from enum import Enum

from backend.app.config import settings
from backend.app.models import (
    ChatMessage,
    MultiModalState,
    LearningState,
    AdaptiveResponse,
    LearningPathRecommendation
)

try:
    from langchain_openai import ChatOpenAI
    from langchain.schema import HumanMessage, SystemMessage, AIMessage
    from langchain.callbacks.manager import CallbackManager
    HAS_LANGCHAIN_LLM = True
except ImportError:
    HAS_LANGCHAIN_LLM = False


class ToneType(str, Enum):
    """语气类型"""
    ENCOURAGING = "encouraging"
    PATIENT = "patient"
    CHALLENGING = "challenging"
    NEUTRAL = "neutral"
    EXCITED = "excited"
    CALM = "calm"


class ContentDensity(str, Enum):
    """内容密度"""
    SPARSE = "sparse"
    NORMAL = "normal"
    DENSE = "dense"


class ColorTheme(str, Enum):
    """界面主题"""
    CALMING = "calming"
    ENERGIZING = "energizing"
    FOCUSED = "focused"
    DEFAULT = "default"


class PedagogyEngine:
    """
    教学策略引擎
    根据用户的情绪状态和学习状态动态调整教学策略
    """
    
    def __init__(self):
        self._state_history = deque(maxlen=100)
        self._strategy_cache = {}
        
        self._learning_state_strategies = {
            LearningState.CONFUSED: {
                "tone": ToneType.PATIENT,
                "density": ContentDensity.SPARSE,
                "color_theme": ColorTheme.CALMING,
                "explanation": "用户感到困惑，需要更简单、分步的解释"
            },
            LearningState.FRUSTRATED: {
                "tone": ToneType.ENCOURAGING,
                "density": ContentDensity.SPARSE,
                "color_theme": ColorTheme.CALMING,
                "explanation": "用户感到沮丧，需要鼓励和积极的反馈"
            },
            LearningState.BORED: {
                "tone": ToneType.EXCITED,
                "density": ContentDensity.DENSE,
                "color_theme": ColorTheme.ENERGIZING,
                "explanation": "用户感到无聊，需要更有趣、挑战性的内容"
            },
            LearningState.EXCITED: {
                "tone": ToneType.EXCITED,
                "density": ContentDensity.DENSE,
                "color_theme": ColorTheme.ENERGIZING,
                "explanation": "用户很兴奋，可以推进更有挑战性的内容"
            },
            LearningState.FOCUSED: {
                "tone": ToneType.NEUTRAL,
                "density": ContentDensity.NORMAL,
                "color_theme": ColorTheme.FOCUSED,
                "explanation": "用户专注，保持当前节奏"
            },
            LearningState.UNDERSTANDING: {
                "tone": ToneType.ENCOURAGING,
                "density": ContentDensity.NORMAL,
                "color_theme": ColorTheme.DEFAULT,
                "explanation": "用户理解中，给予积极反馈"
            }
        }
    
    def analyze_state(self, state: MultiModalState) -> Dict[str, Any]:
        """
        分析多模态状态，生成教学策略
        
        Args:
            state: 多模态状态
            
        Returns:
            Dict: 教学策略配置
        """
        self._state_history.append(state)
        
        learning_state = state.learning_state
        strategy = self._learning_state_strategies.get(
            learning_state,
            self._learning_state_strategies[LearningState.NEUTRAL]
        )
        
        trend = self._analyze_trend()
        
        adjusted_strategy = self._adjust_strategy(strategy.copy(), trend, state)
        
        return adjusted_strategy
    
    def _analyze_trend(self) -> Dict[str, str]:
        """
        分析最近的状态趋势
        
        Returns:
            Dict: 趋势分析
        """
        if len(self._state_history) < 5:
            return {"direction": "stable", "magnitude": "none"}
        
        recent = list(self._state_history)[-5:]
        
        focus_values = [s.overall_focus for s in recent]
        confusion_values = [s.overall_confusion for s in recent]
        
        focus_trend = self._calculate_trend(focus_values)
        confusion_trend = self._calculate_trend(confusion_values)
        
        return {
            "focus_trend": focus_trend,
            "confusion_trend": confusion_trend,
            "direction": "improving" if focus_trend == "rising" and confusion_trend == "falling" 
                       else "declining" if focus_trend == "falling" and confusion_trend == "rising"
                       else "stable"
        }
    
    def _calculate_trend(self, values: List[float]) -> str:
        """计算数值趋势"""
        if len(values) < 2:
            return "stable"
        
        first_half = values[:len(values)//2]
        second_half = values[len(values)//2:]
        
        first_avg = sum(first_half) / len(first_half) if first_half else 0
        second_avg = sum(second_half) / len(second_half) if second_half else 0
        
        diff = second_avg - first_avg
        
        if abs(diff) < 0.05:
            return "stable"
        elif diff > 0:
            return "rising"
        else:
            return "falling"
    
    def _adjust_strategy(
        self,
        strategy: Dict,
        trend: Dict,
        current_state: MultiModalState
    ) -> Dict:
        """
        根据趋势和当前状态调整策略
        """
        direction = trend.get("direction", "stable")
        focus = current_state.overall_focus
        confusion = current_state.overall_confusion
        
        if direction == "declining" or confusion > 0.6:
            if strategy["density"] == ContentDensity.DENSE:
                strategy["density"] = ContentDensity.NORMAL
            elif strategy["density"] == ContentDensity.NORMAL:
                strategy["density"] = ContentDensity.SPARSE
            
            strategy["tone"] = ToneType.PATIENT
            strategy["color_theme"] = ColorTheme.CALMING
            strategy["explanation"] = "用户状态下降，降低难度和密度"
        
        elif direction == "improving" and focus > 0.7:
            if strategy["density"] == ContentDensity.SPARSE:
                strategy["density"] = ContentDensity.NORMAL
            elif strategy["density"] == ContentDensity.NORMAL:
                strategy["density"] = ContentDensity.DENSE
            
            strategy["tone"] = ToneType.CHALLENGING
            strategy["explanation"] = "用户状态改善，可以增加挑战"
        
        return strategy
    
    def generate_system_prompt(self, state: MultiModalState, context: List[str]) -> str:
        """
        生成针对当前状态的系统提示词
        
        Args:
            state: 多模态状态
            context: RAG检索到的上下文
            
        Returns:
            str: 系统提示词
        """
        strategy = self.analyze_state(state)
        
        tone_instructions = {
            ToneType.ENCOURAGING: "使用鼓励的语气，积极肯定用户的努力，给出建设性的反馈",
            ToneType.PATIENT: "使用耐心的语气，解释要简单明了，必要时重复关键概念",
            ToneType.CHALLENGING: "使用激发思考的语气，提出有挑战性的问题，引导用户深入思考",
            ToneType.NEUTRAL: "使用平衡的语气，清晰解释概念，适时提问检查理解",
            ToneType.EXCITED: "使用热情的语气，分享有趣的见解，展示对主题的热情",
            ToneType.CALM: "使用平静的语气，放慢节奏，给用户时间消化"
        }
        
        density_instructions = {
            ContentDensity.SPARSE: "每次只解释一个概念，使用简单的语言和例子，避免信息过载",
            ContentDensity.NORMAL: "平衡信息密度，在概念之间自然过渡，适当使用例子",
            ContentDensity.DENSE: "可以快速推进，假设用户有一定基础，适当提及相关概念"
        }
        
        learning_state_description = {
            LearningState.CONFUSED: "用户看起来很困惑，可能需要从头开始或使用更简单的类比",
            LearningState.FRUSTRATED: "用户看起来很沮丧，需要鼓励和小的胜利来重建信心",
            LearningState.BORED: "用户看起来有些无聊，需要更有趣或更有挑战性的内容",
            LearningState.EXCITED: "用户很投入和兴奋，可以加快节奏并探索更深的内容",
            LearningState.FOCUSED: "用户非常专注，保持当前节奏即可",
            LearningState.UNDERSTANDING: "用户正在理解中，给予积极反馈并继续推进"
        }
        
        tone = strategy.get("tone", ToneType.NEUTRAL)
        density = strategy.get("density", ContentDensity.NORMAL)
        
        prompt_parts = [
            "你是一位优秀的个性化学习伴侣，能够根据学习者的情绪状态调整教学方式。",
            "",
            "## 当前学习者状态分析",
            f"- 学习状态: {state.learning_state.value}",
            f"- 专注度: {state.overall_focus:.0%}",
            f"- 困惑度: {state.overall_confusion:.0%}",
            f"- 参与度: {state.overall_engagement:.0%}",
            "",
            learning_state_description.get(state.learning_state, ""),
            "",
            "## 教学指导",
            tone_instructions.get(tone, tone_instructions[ToneType.NEUTRAL]),
            "",
            density_instructions.get(density, density_instructions[ContentDensity.NORMAL]),
        ]
        
        if context:
            prompt_parts.extend([
                "",
                "## 相关上下文 (来自知识库)",
                "请在回答中适当引用以下相关内容：",
            ])
            for i, ctx in enumerate(context, 1):
                prompt_parts.append(f"\n[{i}] {ctx[:500]}...")
        
        prompt_parts.extend([
            "",
            "## 输出要求",
            "1. 回答要个性化，体现对用户情绪状态的理解",
            "2. 如果用户感到困惑，要确认他们是否理解，必要时使用类比",
            "3. 如果用户感到无聊，要引入更有趣的例子或挑战性问题",
            "4. 始终保持鼓励和支持的态度",
            "5. 适当使用提问来检查用户的理解程度",
            "",
            "请用中文回答。"
        ])
        
        return "\n".join(prompt_parts)
    
    def recommend_learning_path(
        self,
        current_topic: str,
        state: MultiModalState,
        conversation_history: List[ChatMessage]
    ) -> LearningPathRecommendation:
        """
        推荐下一步学习路径
        
        Args:
            current_topic: 当前主题
            state: 多模态状态
            conversation_history: 对话历史
            
        Returns:
            LearningPathRecommendation: 学习路径推荐
        """
        focus = state.overall_focus
        confusion = state.overall_confusion
        learning_state = state.learning_state
        
        recommendation = LearningPathRecommendation(
            current_topic=current_topic,
            difficulty_adjustment="maintain"
        )
        
        if confusion > 0.6 or learning_state == LearningState.CONFUSED:
            recommendation.difficulty_adjustment = "easier"
            recommendation.explanation = "用户感到困惑，建议复习基础概念"
            recommendation.recommended_next_topics = [
                f"复习{current_topic}的基础",
                f"{current_topic}的简单例子",
                "相关基础知识回顾"
            ]
            recommendation.reason = "高困惑度表明需要更多基础铺垫"
        
        elif focus > 0.8 and confusion < 0.2 and learning_state == LearningState.EXCITED:
            recommendation.difficulty_adjustment = "harder"
            recommendation.explanation = "用户高度专注且理解良好，可以进阶"
            recommendation.recommended_next_topics = [
                f"{current_topic}的高级应用",
                f"{current_topic}的挑战题目",
                "相关高级主题探索"
            ]
            recommendation.reason = "高专注度和低困惑度表明准备好接受挑战"
        
        elif (focus > 0.5 and confusion < 0.4) or learning_state == LearningState.FOCUSED:
            recommendation.difficulty_adjustment = "maintain"
            recommendation.explanation = "用户学习状态良好，继续当前难度"
            recommendation.recommended_next_topics = [
                f"继续{current_topic}的下一主题",
                f"{current_topic}的更多实例",
                "实践练习"
            ]
            recommendation.reason = "平衡的专注度和困惑度，节奏合适"
        
        elif learning_state == LearningState.BORED:
            recommendation.difficulty_adjustment = "harder"
            recommendation.explanation = "用户可能感到无聊，建议更有挑战性的内容"
            recommendation.recommended_next_topics = [
                f"{current_topic}的有趣应用",
                "跨主题连接",
                "项目式学习"
            ]
            recommendation.reason = "需要更引人入胜的内容来恢复兴趣"
        
        else:
            recommendation.difficulty_adjustment = "maintain"
            recommendation.explanation = "保持当前学习节奏"
            recommendation.recommended_next_topics = [
                f"继续{current_topic}",
                "检查理解程度",
                "小测验"
            ]
            recommendation.reason = "继续观察学习状态"
        
        return recommendation


class LLMService:
    """
    大语言模型服务
    处理与LLM的交互，支持流式响应
    """
    
    def __init__(self):
        self._llm = None
        self._initialized = False
        self._conversation_history = deque(maxlen=20)
        self.pedagogy_engine = PedagogyEngine()
    
    def initialize(self) -> bool:
        """初始化LLM服务"""
        if self._initialized:
            return True
        
        if not HAS_LANGCHAIN_LLM:
            print("警告: langchain未安装，LLM功能不可用")
            return False
        
        if not settings.OPENAI_API_KEY:
            print("警告: 未配置OpenAI API Key，LLM功能不可用")
            return False
        
        try:
            self._llm = ChatOpenAI(
                model=settings.LLM_MODEL,
                temperature=settings.LLM_TEMPERATURE,
                openai_api_key=settings.OPENAI_API_KEY,
                openai_api_base=settings.OPENAI_BASE_URL
            )
            
            self._initialized = True
            return True
            
        except Exception as e:
            print(f"LLM服务初始化失败: {e}")
            return False
    
    def _format_messages(
        self,
        system_prompt: str,
        user_message: str,
        history: List[ChatMessage]
    ) -> List:
        """格式化消息供LLM处理"""
        messages = [SystemMessage(content=system_prompt)]
        
        for msg in history:
            if msg.role == "user":
                messages.append(HumanMessage(content=msg.content))
            elif msg.role == "assistant":
                messages.append(AIMessage(content=msg.content))
        
        messages.append(HumanMessage(content=user_message))
        
        return messages
    
    async def generate_response(
        self,
        user_message: str,
        state: MultiModalState,
        context: List[str],
        history: List[ChatMessage]
    ) -> AdaptiveResponse:
        """
        生成自适应响应
        
        Args:
            user_message: 用户消息
            state: 多模态状态
            context: RAG上下文
            history: 对话历史
            
        Returns:
            AdaptiveResponse: 自适应响应
        """
        if not self._initialized and not self.initialize():
            return self._generate_fallback_response(user_message, state)
        
        try:
            system_prompt = self.pedagogy_engine.generate_system_prompt(state, context)
            
            messages = self._format_messages(system_prompt, user_message, history)
            
            response = await asyncio.to_thread(self._llm.invoke, messages)
            
            strategy = self.pedagogy_engine.analyze_state(state)
            
            adaptive_response = AdaptiveResponse(
                message=response.content,
                tone=strategy.get("tone", ToneType.NEUTRAL).value,
                content_density=strategy.get("density", ContentDensity.NORMAL).value,
                ui_color_suggestion=strategy.get("color_theme", ColorTheme.DEFAULT).value,
                learning_state=state.learning_state,
                confidence=0.8,
                related_context=context[:3] if context else None,
                follow_up_suggestions=self._generate_follow_up_suggestions(
                    user_message, response.content, state
                )
            )
            
            return adaptive_response
            
        except Exception as e:
            print(f"LLM生成响应错误: {e}")
            return self._generate_fallback_response(user_message, state)
    
    async def generate_stream_response(
        self,
        user_message: str,
        state: MultiModalState,
        context: List[str],
        history: List[ChatMessage]
    ):
        """
        生成流式响应 (异步生成器)
        
        Yields:
            str: 流式输出的文本块
        """
        if not self._initialized and not self.initialize():
            fallback = self._generate_fallback_response(user_message, state)
            yield fallback.message
            return
        
        try:
            system_prompt = self.pedagogy_engine.generate_system_prompt(state, context)
            messages = self._format_messages(system_prompt, user_message, history)
            
            stream = await asyncio.to_thread(self._llm.stream, messages)
            
            for chunk in stream:
                if chunk.content:
                    yield chunk.content
                    
        except Exception as e:
            print(f"流式响应错误: {e}")
            fallback = self._generate_fallback_response(user_message, state)
            yield fallback.message
    
    def _generate_fallback_response(
        self,
        user_message: str,
        state: MultiModalState
    ) -> AdaptiveResponse:
        """生成备用响应"""
        strategy = self.pedagogy_engine.analyze_state(state)
        
        if state.learning_state == LearningState.CONFUSED:
            message = f"我理解你现在可能对'{user_message}'有点困惑。让我尝试用更简单的方式来解释..."
        elif state.learning_state == LearningState.FRUSTRATED:
            message = f"别着急，学习需要过程。让我们一步一步来解决'{user_message}'这个问题。"
        elif state.learning_state == LearningState.BORED:
            message = f"让我给你展示一些'{user_message}'更有趣的应用场景！"
        else:
            message = f"让我们来探讨一下'{user_message}'这个话题。"
        
        return AdaptiveResponse(
            message=message,
            tone=strategy.get("tone", ToneType.NEUTRAL).value,
            content_density=strategy.get("density", ContentDensity.NORMAL).value,
            ui_color_suggestion=strategy.get("color_theme", ColorTheme.DEFAULT).value,
            learning_state=state.learning_state,
            confidence=0.5
        )
    
    def _generate_follow_up_suggestions(
        self,
        user_message: str,
        response: str,
        state: MultiModalState
    ) -> List[str]:
        """生成跟进建议问题"""
        suggestions = []
        
        if state.learning_state == LearningState.CONFUSED:
            suggestions.extend([
                "你觉得哪部分最难理解？",
                "需要我用另一种方式解释吗？",
                "要不要举个更简单的例子？"
            ])
        elif state.learning_state == LearningState.FOCUSED or state.learning_state == LearningState.EXCITED:
            suggestions.extend([
                "想深入了解哪个方面？",
                "要不要试试实践一下？",
                "还有什么想探索的？"
            ])
        elif state.learning_state == LearningState.BORED:
            suggestions.extend([
                "想看看实际应用案例吗？",
                "要不要挑战一下更难的？",
                "想了解相关的其他知识吗？"
            ])
        else:
            suggestions.extend([
                "有什么疑问吗？",
                "想继续深入了解吗？",
                "需要我解释其他部分吗？"
            ])
        
        return suggestions[:3]
    
    def recommend_learning_path(
        self,
        current_topic: str,
        state: MultiModalState,
        history: List[ChatMessage]
    ) -> LearningPathRecommendation:
        """推荐学习路径"""
        return self.pedagogy_engine.recommend_learning_path(current_topic, state, history)


llm_service = LLMService()
