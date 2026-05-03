"""
系统日志和错误处理
System Logging & Error Handling
"""

import os
import sys
import traceback
import logging
from datetime import datetime
from typing import Optional, Dict, Any, List
from enum import Enum
from dataclasses import dataclass, field
from collections import deque


class ErrorCode(Enum):
    """错误码枚举"""
    
    SUCCESS = 0
    
    AUTH_INVALID_CREDENTIALS = 1001
    AUTH_TOKEN_EXPIRED = 1002
    AUTH_TOKEN_INVALID = 1003
    AUTH_PERMISSION_DENIED = 1004
    AUTH_USER_NOT_FOUND = 1005
    AUTH_USER_INACTIVE = 1006
    AUTH_PASSWORD_INCORRECT = 1007
    AUTH_SESSION_EXPIRED = 1008
    
    RATE_LIMIT_EXCEEDED = 2001
    RATE_LIMIT_BLOCKED = 2002
    
    VALIDATION_ERROR = 3001
    VALIDATION_MISSING_FIELD = 3002
    VALIDATION_INVALID_FORMAT = 3003
    VALIDATION_TOO_LONG = 3004
    VALIDATION_TOO_SHORT = 3005
    VALIDATION_OUT_OF_RANGE = 3006
    
    FILE_UPLOAD_ERROR = 4001
    FILE_TOO_LARGE = 4002
    FILE_TYPE_NOT_ALLOWED = 4003
    FILE_NAME_CONFLICT = 4004
    FILE_NOT_FOUND = 4005
    FILE_METADATA_ERROR = 4006
    FILE_CORRUPTED = 4007
    
    RAG_INDEX_ERROR = 5001
    RAG_SEARCH_ERROR = 5002
    RAG_DOCUMENT_ERROR = 5003
    
    LLM_SERVICE_ERROR = 6001
    LLM_TIMEOUT = 6002
    LLM_RATE_LIMIT = 6003
    LLM_INVALID_REQUEST = 6004
    
    EMOTION_ANALYSIS_ERROR = 7001
    MEDIA_PROCESS_ERROR = 7002
    WEBCAM_ERROR = 7003
    MICROPHONE_ERROR = 7004
    
    SESSION_ERROR = 8001
    SESSION_NOT_FOUND = 8002
    SESSION_EXPIRED = 8003
    
    INTERNAL_ERROR = 9001
    SERVICE_UNAVAILABLE = 9002
    DATABASE_ERROR = 9003
    NETWORK_ERROR = 9004


ERROR_MESSAGES: Dict[ErrorCode, str] = {
    ErrorCode.SUCCESS: "操作成功",
    
    ErrorCode.AUTH_INVALID_CREDENTIALS: "用户名或密码错误",
    ErrorCode.AUTH_TOKEN_EXPIRED: "登录已过期，请重新登录",
    ErrorCode.AUTH_TOKEN_INVALID: "无效的访问令牌",
    ErrorCode.AUTH_PERMISSION_DENIED: "权限不足，无法执行此操作",
    ErrorCode.AUTH_USER_NOT_FOUND: "用户不存在",
    ErrorCode.AUTH_USER_INACTIVE: "账户已被停用",
    ErrorCode.AUTH_PASSWORD_INCORRECT: "密码错误",
    ErrorCode.AUTH_SESSION_EXPIRED: "会话已过期",
    
    ErrorCode.RATE_LIMIT_EXCEEDED: "请求过于频繁，请稍后再试",
    ErrorCode.RATE_LIMIT_BLOCKED: "操作被临时限制，请稍后再试",
    
    ErrorCode.VALIDATION_ERROR: "参数验证失败",
    ErrorCode.VALIDATION_MISSING_FIELD: "缺少必填字段: {field}",
    ErrorCode.VALIDATION_INVALID_FORMAT: "格式错误: {field}",
    ErrorCode.VALIDATION_TOO_LONG: "内容过长: {field} (最大{max}字符)",
    ErrorCode.VALIDATION_TOO_SHORT: "内容过短: {field} (最少{min}字符)",
    ErrorCode.VALIDATION_OUT_OF_RANGE: "值超出范围: {field}",
    
    ErrorCode.FILE_UPLOAD_ERROR: "文件上传失败",
    ErrorCode.FILE_TOO_LARGE: "文件过大 (最大{max_size}MB，当前{current_size}MB)",
    ErrorCode.FILE_TYPE_NOT_ALLOWED: "不支持的文件类型 (支持: {allowed})",
    ErrorCode.FILE_NAME_CONFLICT: "文件名已存在，请使用其他名称或选择重命名",
    ErrorCode.FILE_NOT_FOUND: "文件不存在",
    ErrorCode.FILE_METADATA_ERROR: "无法解析文件元数据，文件可能已损坏或格式不兼容",
    ErrorCode.FILE_CORRUPTED: "文件已损坏或格式无效",
    
    ErrorCode.RAG_INDEX_ERROR: "知识库索引错误",
    ErrorCode.RAG_SEARCH_ERROR: "知识库检索失败",
    ErrorCode.RAG_DOCUMENT_ERROR: "文档处理失败",
    
    ErrorCode.LLM_SERVICE_ERROR: "AI服务暂时不可用",
    ErrorCode.LLM_TIMEOUT: "AI响应超时，请重试",
    ErrorCode.LLM_RATE_LIMIT: "AI服务请求受限，请稍后再试",
    ErrorCode.LLM_INVALID_REQUEST: "AI请求格式错误",
    
    ErrorCode.EMOTION_ANALYSIS_ERROR: "情绪分析失败",
    ErrorCode.MEDIA_PROCESS_ERROR: "媒体处理失败",
    ErrorCode.WEBCAM_ERROR: "无法访问摄像头",
    ErrorCode.MICROPHONE_ERROR: "无法访问麦克风",
    
    ErrorCode.SESSION_ERROR: "会话错误",
    ErrorCode.SESSION_NOT_FOUND: "会话不存在",
    ErrorCode.SESSION_EXPIRED: "会话已过期",
    
    ErrorCode.INTERNAL_ERROR: "服务器内部错误",
    ErrorCode.SERVICE_UNAVAILABLE: "服务暂时不可用",
    ErrorCode.DATABASE_ERROR: "数据库操作失败",
    ErrorCode.NETWORK_ERROR: "网络连接错误",
}


@dataclass
class ErrorDetail:
    """错误详情"""
    code: ErrorCode
    message: str
    user_message: str
    details: Dict[str, Any] = field(default_factory=dict)
    traceback: Optional[str] = None
    timestamp: datetime = field(default_factory=datetime.now)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "error": {
                "code": self.code.value,
                "type": self.code.name,
                "message": self.user_message,
                "details": self.details
            },
            "timestamp": self.timestamp.isoformat(),
            "request_id": self.details.get("request_id")
        }


class AppLogger:
    """应用日志器"""
    
    _instance: Optional['AppLogger'] = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance
    
    def __init__(self):
        if self._initialized:
            return
        
        self._initialized = True
        self._setup_logger()
        
        self._error_buffer: deque = deque(maxlen=1000)
        self._access_buffer: deque = deque(maxlen=10000)
    
    def _setup_logger(self):
        """设置日志"""
        self.logger = logging.getLogger("learning_companion")
        self.logger.setLevel(logging.DEBUG)
        
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)
        console_formatter = logging.Formatter(
            '%(asctime)s - %(levelname)s - %(message)s',
            datefmt='%H:%M:%S'
        )
        console_handler.setFormatter(console_formatter)
        
        log_dir = os.getenv("LOG_DIR", "./logs")
        os.makedirs(log_dir, exist_ok=True)
        
        today = datetime.now().strftime("%Y-%m-%d")
        file_handler = logging.FileHandler(
            os.path.join(log_dir, f"app_{today}.log"),
            encoding='utf-8'
        )
        file_handler.setLevel(logging.DEBUG)
        file_formatter = logging.Formatter(
            '%(asctime)s - %(levelname)s - [%(name)s] - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        file_handler.setFormatter(file_formatter)
        
        self.logger.addHandler(console_handler)
        self.logger.addHandler(file_handler)
    
    def log_access(
        self,
        method: str,
        path: str,
        status_code: int,
        duration_ms: float,
        client_ip: str,
        user_id: Optional[str] = None,
        request_id: Optional[str] = None
    ):
        """记录访问日志"""
        log_entry = {
            "timestamp": datetime.now(),
            "method": method,
            "path": path,
            "status_code": status_code,
            "duration_ms": duration_ms,
            "client_ip": client_ip,
            "user_id": user_id,
            "request_id": request_id
        }
        
        self._access_buffer.append(log_entry)
        
        level = logging.INFO if status_code < 400 else logging.WARNING
        status_str = "✓" if status_code < 400 else "✗"
        message = f"{status_str} [{status_code}] {method} {path} ({duration_ms:.1f}ms) IP:{client_ip}"
        if user_id:
            message += f" User:{user_id}"
        
        self.logger.log(level, message)
    
    def log_error(
        self,
        error_code: ErrorCode,
        error_detail: ErrorDetail,
        exception: Optional[Exception] = None
    ):
        """记录错误日志"""
        self._error_buffer.append(error_detail)
        
        tb_str = ""
        if exception:
            tb_str = ''.join(traceback.format_exception(
                type(exception),
                exception,
                exception.__traceback__
            ))
        
        message = f"[{error_code.name}] {error_detail.message}"
        if tb_str:
            message += f"\n{tb_str}"
        
        self.logger.error(message)
    
    def log_warning(
        self,
        message: str,
        details: Optional[Dict[str, Any]] = None
    ):
        """记录警告"""
        self.logger.warning(f"{message} | Details: {details}")
    
    def log_info(
        self,
        message: str,
        details: Optional[Dict[str, Any]] = None
    ):
        """记录信息"""
        self.logger.info(f"{message}" + (f" | Details: {details}" if details else ""))
    
    def log_debug(
        self,
        message: str,
        details: Optional[Dict[str, Any]] = None
    ):
        """记录调试"""
        self.logger.debug(f"{message}" + (f" | Details: {details}" if details else ""))
    
    def get_recent_errors(self, limit: int = 100) -> List[ErrorDetail]:
        """获取最近的错误"""
        return list(self._error_buffer)[-limit:]
    
    def get_recent_access(self, limit: int = 100) -> List[Dict]:
        """获取最近的访问日志"""
        return list(self._access_buffer)[-limit:]


app_logger = AppLogger()


def create_error_detail(
    code: ErrorCode,
    message: Optional[str] = None,
    user_message: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
    exception: Optional[Exception] = None,
    request_id: Optional[str] = None
) -> ErrorDetail:
    """创建错误详情"""
    base_message = message or ERROR_MESSAGES.get(code, "未知错误")
    base_user_message = user_message or ERROR_MESSAGES.get(code, "系统错误，请稍后重试")
    
    if details and "field" in details:
        base_message = base_message.replace("{field}", details["field"])
        base_user_message = base_user_message.replace("{field}", details["field"])
    
    tb_str = None
    if exception:
        tb_str = ''.join(traceback.format_exception(
            type(exception),
            exception,
            exception.__traceback__
        ))
    
    all_details = details or {}
    if request_id:
        all_details["request_id"] = request_id
    
    return ErrorDetail(
        code=code,
        message=base_message,
        user_message=base_user_message,
        details=all_details,
        traceback=tb_str
    )


def log_and_create_error(
    code: ErrorCode,
    message: Optional[str] = None,
    user_message: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
    exception: Optional[Exception] = None,
    request_id: Optional[str] = None
) -> ErrorDetail:
    """记录并创建错误"""
    error_detail = create_error_detail(
        code, message, user_message, details, exception, request_id
    )
    
    app_logger.log_error(code, error_detail, exception)
    
    return error_detail
