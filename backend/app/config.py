"""
系统配置管理
System Configuration Management
"""

import os
from typing import Optional
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    """应用配置类"""
    
    APP_NAME: str = "情绪感知学习伴侣"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = True
    
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    
    OPENAI_API_KEY: Optional[str] = os.getenv("OPENAI_API_KEY")
    OPENAI_BASE_URL: Optional[str] = os.getenv("OPENAI_BASE_URL")
    LLM_MODEL: str = os.getenv("LLM_MODEL", "gpt-3.5-turbo")
    LLM_TEMPERATURE: float = 0.7
    
    CHROMA_PERSIST_DIR: str = "./data/chroma"
    KNOWLEDGE_BASE_DIR: str = "./data/knowledge"
    
    EMOTION_HISTORY_WINDOW: int = 30
    FOCUS_THRESHOLD: float = 0.5
    CONFUSION_THRESHOLD: float = 0.4
    
    WEBSOCKET_PING_INTERVAL: int = 30
    WEBSOCKET_PING_TIMEOUT: int = 10
    
    MAX_SESSION_DURATION: int = 3600
    
    class Config:
        env_file = ".env"
        case_sensitive = True


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
