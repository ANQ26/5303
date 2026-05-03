"""
系统配置管理 (增强版)
System Configuration Management (Enhanced)

新增配置:
- JWT认证
- 接口限流
- 日志管理
- 自动备份
- 安全设置
"""

import os
from typing import Optional, List
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    """应用配置类"""
    
    # ========== 基础配置 ==========
    APP_NAME: str = "情绪感知学习伴侣"
    APP_VERSION: str = "2.0.0"
    DEBUG: bool = True
    
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    
    # ========== CORS配置 ==========
    CORS_ORIGINS: List[str] = ["*"]
    
    # ========== OpenAI/LLM配置 ==========
    OPENAI_API_KEY: Optional[str] = os.getenv("OPENAI_API_KEY")
    OPENAI_BASE_URL: Optional[str] = os.getenv("OPENAI_BASE_URL")
    LLM_MODEL: str = os.getenv("LLM_MODEL", "gpt-3.5-turbo")
    LLM_TEMPERATURE: float = 0.7
    
    # ========== 数据存储配置 ==========
    CHROMA_PERSIST_DIR: str = "./data/chroma"
    KNOWLEDGE_BASE_DIR: str = "./data/knowledge"
    BACKUP_DIR: str = "./data/backups"
    LOG_DIR: str = "./data/logs"
    TEMP_DIR: str = "./data/temp"
    
    # ========== 情绪分析配置 ==========
    EMOTION_HISTORY_WINDOW: int = 30
    FOCUS_THRESHOLD: float = 0.5
    CONFUSION_THRESHOLD: float = 0.4
    
    # ========== WebSocket配置 ==========
    WEBSOCKET_PING_INTERVAL: int = 30
    WEBSOCKET_PING_TIMEOUT: int = 10
    MAX_WEBSOCKET_CONNECTIONS_PER_USER: int = 10
    
    # ========== 会话管理配置 ==========
    MAX_SESSION_DURATION: int = 3600
    SESSION_CLEANUP_INTERVAL: int = 300
    
    # ========== JWT认证配置 ==========
    JWT_SECRET_KEY: str = os.getenv(
        "JWT_SECRET_KEY",
        "your-super-secret-key-change-in-production-please-123456"
    )
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    
    # ========== 限流配置 ==========
    RATE_LIMIT_ENABLED: bool = True
    
    # IP级限流配置 (请求数/分钟)
    RATE_LIMIT_IP_LOGIN: int = 10
    RATE_LIMIT_IP_HEAVY: int = 60
    RATE_LIMIT_IP_LIGHT: int = 300
    
    # 用户级限流配置 (请求数/分钟)
    RATE_LIMIT_USER_LOGIN: int = 30
    RATE_LIMIT_USER_CHAT: int = 100
    RATE_LIMIT_USER_UPLOAD: int = 30
    RATE_LIMIT_USER_HEAVY: int = 200
    
    # 滑动窗口大小 (秒)
    RATE_LIMIT_WINDOW_SECONDS: int = 60
    
    # ========== 文件上传配置 ==========
    MAX_FILE_SIZE_MB: int = 50
    ALLOWED_FILE_TYPES: List[str] = [
        ".txt", ".pdf", ".docx", ".doc", ".md",
        ".png", ".jpg", ".jpeg", ".gif",
        ".wav", ".mp3", ".m4a", ".ogg"
    ]
    
    # ========== 日志配置 ==========
    LOG_LEVEL: str = "DEBUG" if DEBUG else "INFO"
    LOG_MAX_FILES: int = 30
    LOG_MAX_FILE_SIZE_MB: int = 100
    
    # ========== 备份配置 ==========
    BACKUP_ENABLED: bool = True
    BACKUP_INTERVAL_HOURS: int = 24
    BACKUP_MAX_COUNT: int = 7
    BACKUP_COMPRESS: bool = True
    
    # ========== 日志保留配置 ==========
    LOG_RETENTION_DAYS: int = 30
    TEMP_RETENTION_HOURS: int = 24
    
    # ========== 安全配置 ==========
    SECURITY_XSS_PROTECTION: bool = True
    SECURITY_SQL_INJECTION_PROTECTION: bool = True
    SECURITY_FILE_TYPE_VALIDATION: bool = True
    
    # ========== 路径注入保护 ==========
    SECURITY_PATH_BLOCK_LIST: List[str] = [
        "..",
        "~",
        "/etc",
        "/root",
        "C:\\Windows",
        "C:\\Program Files",
        "proc",
        "boot.ini",
        "ntldr",
        "win.ini",
    ]
    
    # ========== SQL注入关键词 ==========
    SECURITY_SQL_KEYWORDS: List[str] = [
        "DROP TABLE",
        "DROP DATABASE",
        "DELETE FROM",
        "INSERT INTO",
        "UPDATE",
        "UNION SELECT",
        "UNION ALL SELECT",
        "EXEC(",
        "EXECUTE(",
        "sp_executesql",
        "xp_cmdshell",
        "OR 1=1",
        "OR '1'='1",
        "OR \"1\"=\"1",
        "--",
        "/*",
        "*/",
        ";",
    ]
    
    # ========== XSS危险模式 ==========
    SECURITY_XSS_PATTERNS: List[str] = [
        "<script",
        "</script",
        "javascript:",
        "onerror=",
        "onload=",
        "onclick=",
        "onmouseover=",
        "onfocus=",
        "onblur=",
        "data:text/html",
        "data:text/javascript",
        "<iframe",
        "</iframe",
        "<object",
        "<embed",
        "<svg",
        "<link",
    ]
    
    class Config:
        env_file = ".env"
        case_sensitive = True


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
