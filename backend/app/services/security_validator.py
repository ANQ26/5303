"""
安全验证模块
Security Validation Module
"""

import re
import html
import unicodedata
from typing import Optional, List, Dict, Any, Tuple
from dataclasses import dataclass
from enum import Enum
import uuid
from datetime import datetime


class ValidationLevel(Enum):
    """验证级别"""
    LAX = "lax"
    STANDARD = "standard"
    STRICT = "strict"


@dataclass
class ValidationResult:
    """验证结果"""
    valid: bool
    errors: List[str]
    warnings: List[str]
    sanitized_value: Any = None


class SecurityValidator:
    """
    安全验证器
    提供输入验证、XSS防护、SQL注入防护等功能
    """
    
    DANGEROUS_PATTERNS = [
        (r'<\s*script', '脚本标签'),
        (r'javascript\s*:', 'JavaScript协议'),
        (r'on\w+\s*=', '事件处理器'),
        (r'expression\s*\(', 'CSS表达式'),
        (r'vbscript\s*:', 'VBScript协议'),
        (r'data\s*:', 'Data协议'),
        (r'<\s*iframe', 'iframe标签'),
        (r'<\s*object', 'object标签'),
        (r'<\s*embed', 'embed标签'),
        (r'--\s*>', 'SQL注释'),
        (r';\s*--', 'SQL注入'),
        (r"('\s*or\s*'\s*')", 'SQL注入'),
        (r';\s*drop\s+table', 'SQL注入'),
        (r';\s*delete\s+from', 'SQL注入'),
        (r'union\s+select', 'SQL注入'),
        (r'exec\s*\(', '命令执行'),
        (r'system\s*\(', '命令执行'),
        (r'eval\s*\(', '代码执行'),
        (r'__import__', 'Python导入'),
        (r'os\.system', '系统命令'),
        (r'subprocess', '子进程'),
    ]
    
    EMAIL_PATTERN = re.compile(
        r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    )
    
    USERNAME_PATTERN = re.compile(
        r'^[a-zA-Z0-9_]{3,50}$'
    )
    
    PHONE_PATTERN = re.compile(
        r'^1[3-9]\d{9}$'
    )
    
    URL_PATTERN = re.compile(
        r'^https?://[a-zA-Z0-9][-a-zA-Z0-9]*(\.[a-zA-Z0-9][-a-zA-Z0-9]*)*(:\d+)?(/[^\s]*)?$'
    )
    
    SAFE_EXTENSIONS = {
        '.txt', '.pdf', '.doc', '.docx', '.xls', '.xlsx',
        '.ppt', '.pptx', '.md', '.csv', '.json',
        '.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp',
        '.mp4', '.avi', '.mov', '.wav', '.mp3'
    }
    
    MAX_FILENAME_LENGTH = 255
    MAX_FILE_SIZE_MB = 100
    
    def __init__(self):
        self._dangerous_regex = [
            (re.compile(pattern, re.IGNORECASE), desc)
            for pattern, desc in self.DANGEROUS_PATTERNS
        ]
    
    def sanitize_html(self, value: str) -> str:
        """
        HTML转义
        防止XSS攻击
        """
        if not isinstance(value, str):
            return value
        
        value = html.escape(value)
        
        value = value.replace('javascript:', '', 1)
        value = value.replace('vbscript:', '', 1)
        value = value.replace('data:', '', 1)
        
        return value
    
    def sanitize_special_chars(self, value: str) -> str:
        """
        清理特殊字符
        用于文件名等场景
        """
        if not isinstance(value, str):
            return value
        
        value = unicodedata.normalize('NFKC', value)
        
        value = re.sub(r'[<>:"/\\|?*]', '_', value)
        
        value = value.strip('. ')
        
        return value
    
    def check_dangerous_content(self, value: str) -> Tuple[bool, List[str]]:
        """
        检查危险内容
        返回 (是否安全, 发现的问题列表)
        """
        if not isinstance(value, str):
            return True, []
        
        issues = []
        value_lower = value.lower()
        
        for pattern, desc in self._dangerous_regex:
            if pattern.search(value):
                issues.append(f"检测到潜在危险内容: {desc}")
        
        if '<' in value and '>' in value:
            if re.search(r'<\s*\w+', value):
                issues.append("检测到潜在的HTML标签")
        
        return len(issues) == 0, issues
    
    def validate_string(
        self,
        value: Any,
        min_length: int = 0,
        max_length: int = 10000,
        allow_empty: bool = False,
        check_dangerous: bool = True,
        level: ValidationLevel = ValidationLevel.STANDARD
    ) -> ValidationResult:
        """
        验证字符串输入
        """
        errors = []
        warnings = []
        sanitized = None
        
        if value is None:
            if allow_empty:
                return ValidationResult(
                    valid=True,
                    errors=[],
                    warnings=[],
                    sanitized_value=""
                )
            errors.append("值不能为空")
            return ValidationResult(
                valid=False,
                errors=errors,
                warnings=[]
            )
        
        if not isinstance(value, str):
            if level == ValidationLevel.STRICT:
                errors.append(f"期望字符串类型，实际为 {type(value).__name__}")
                return ValidationResult(valid=False, errors=errors, warnings=[])
            else:
                warnings.append(f"类型转换: {type(value).__name__} -> str")
                value = str(value)
        
        sanitized = value.strip()
        
        if not allow_empty and len(sanitized) == 0:
            errors.append("值不能为空")
            return ValidationResult(valid=False, errors=errors, warnings=[])
        
        if len(sanitized) < min_length:
            errors.append(f"长度不足 (最少 {min_length} 字符，当前 {len(sanitized)} 字符)")
        
        if len(sanitized) > max_length:
            errors.append(f"长度超出限制 (最多 {max_length} 字符，当前 {len(sanitized)} 字符)")
            sanitized = sanitized[:max_length]
        
        if check_dangerous and len(sanitized) > 0:
            safe, issues = self.check_dangerous_content(sanitized)
            if not safe:
                if level == ValidationLevel.STRICT:
                    errors.extend(issues)
                else:
                    warnings.extend(issues)
                    sanitized = self.sanitize_html(sanitized)
        
        return ValidationResult(
            valid=len(errors) == 0,
            errors=errors,
            warnings=warnings,
            sanitized_value=sanitized
        )
    
    def validate_email(
        self,
        value: Any,
        allow_empty: bool = False
    ) -> ValidationResult:
        """
        验证邮箱
        """
        errors = []
        
        if value is None or (isinstance(value, str) and len(value.strip()) == 0):
            if allow_empty:
                return ValidationResult(
                    valid=True,
                    errors=[],
                    warnings=[],
                    sanitized_value=""
                )
            errors.append("邮箱不能为空")
            return ValidationResult(valid=False, errors=errors, warnings=[])
        
        if not isinstance(value, str):
            errors.append("邮箱必须是字符串类型")
            return ValidationResult(valid=False, errors=errors, warnings=[])
        
        sanitized = value.strip().lower()
        
        if not self.EMAIL_PATTERN.match(sanitized):
            errors.append("邮箱格式不正确")
        
        safe, issues = self.check_dangerous_content(sanitized)
        if not safe:
            errors.extend(issues)
        
        return ValidationResult(
            valid=len(errors) == 0,
            errors=errors,
            warnings=[],
            sanitized_value=sanitized
        )
    
    def validate_username(
        self,
        value: Any,
        min_length: int = 3,
        max_length: int = 50
    ) -> ValidationResult:
        """
        验证用户名
        """
        errors = []
        
        if value is None:
            errors.append("用户名不能为空")
            return ValidationResult(valid=False, errors=errors, warnings=[])
        
        if not isinstance(value, str):
            errors.append("用户名必须是字符串类型")
            return ValidationResult(valid=False, errors=errors, warnings=[])
        
        sanitized = value.strip().lower()
        
        if len(sanitized) < min_length:
            errors.append(f"用户名至少 {min_length} 个字符")
        
        if len(sanitized) > max_length:
            errors.append(f"用户名最多 {max_length} 个字符")
        
        if not self.USERNAME_PATTERN.match(sanitized):
            errors.append("用户名只能包含字母、数字和下划线")
        
        return ValidationResult(
            valid=len(errors) == 0,
            errors=errors,
            warnings=[],
            sanitized_value=sanitized
        )
    
    def validate_phone(
        self,
        value: Any,
        allow_empty: bool = False
    ) -> ValidationResult:
        """
        验证手机号（中国）
        """
        errors = []
        
        if value is None or (isinstance(value, str) and len(value.strip()) == 0):
            if allow_empty:
                return ValidationResult(
                    valid=True,
                    errors=[],
                    warnings=[],
                    sanitized_value=""
                )
            errors.append("手机号不能为空")
            return ValidationResult(valid=False, errors=errors, warnings=[])
        
        if not isinstance(value, str):
            value = str(value)
        
        sanitized = re.sub(r'[\s\-\+]', '', value.strip())
        
        if sanitized.startswith('86'):
            sanitized = sanitized[2:]
        
        if not self.PHONE_PATTERN.match(sanitized):
            errors.append("手机号格式不正确")
        
        return ValidationResult(
            valid=len(errors) == 0,
            errors=errors,
            warnings=[],
            sanitized_value=sanitized
        )
    
    def validate_url(
        self,
        value: Any,
        allow_empty: bool = False,
        allowed_schemes: List[str] = ['http', 'https']
    ) -> ValidationResult:
        """
        验证URL
        """
        errors = []
        
        if value is None or (isinstance(value, str) and len(value.strip()) == 0):
            if allow_empty:
                return ValidationResult(
                    valid=True,
                    errors=[],
                    warnings=[],
                    sanitized_value=""
                )
            errors.append("URL不能为空")
            return ValidationResult(valid=False, errors=errors, warnings=[])
        
        if not isinstance(value, str):
            errors.append("URL必须是字符串类型")
            return ValidationResult(valid=False, errors=errors, warnings=[])
        
        sanitized = value.strip()
        
        if allowed_schemes:
            scheme_ok = False
            for scheme in allowed_schemes:
                if sanitized.lower().startswith(f"{scheme}://"):
                    scheme_ok = True
                    break
            if not scheme_ok:
                errors.append(f"URL协议不被允许 (只允许: {allowed_schemes})")
        
        if not self.URL_PATTERN.match(sanitized):
            errors.append("URL格式不正确")
        
        return ValidationResult(
            valid=len(errors) == 0,
            errors=errors,
            warnings=[],
            sanitized_value=sanitized
        )
    
    def validate_filename(
        self,
        filename: str,
        allowed_extensions: Optional[List[str]] = None,
        max_length: int = MAX_FILENAME_LENGTH
    ) -> ValidationResult:
        """
        验证文件名
        """
        errors = []
        warnings = []
        
        if not filename or not isinstance(filename, str):
            errors.append("文件名为空")
            return ValidationResult(valid=False, errors=errors, warnings=[])
        
        sanitized = self.sanitize_special_chars(filename)
        
        if len(sanitized) > max_length:
            errors.append(f"文件名过长 (最多 {max_length} 字符)")
            base, ext = os.path.splitext(sanitized)
            sanitized = base[:max_length - len(ext)] + ext
        
        _, ext = os.path.splitext(sanitized)
        ext = ext.lower()
        
        allowed_exts = allowed_extensions or self.SAFE_EXTENSIONS
        
        if ext not in allowed_exts:
            errors.append(f"不支持的文件类型: {ext} (支持: {allowed_exts})")
        
        if sanitized.startswith('.'):
            warnings.append("文件名以点开头，可能是隐藏文件")
        
        return ValidationResult(
            valid=len(errors) == 0,
            errors=errors,
            warnings=warnings,
            sanitized_value=sanitized
        )
    
    def validate_file_size(
        self,
        size_bytes: int,
        max_size_mb: int = MAX_FILE_SIZE_MB
    ) -> ValidationResult:
        """
        验证文件大小
        """
        errors = []
        
        max_bytes = max_size_mb * 1024 * 1024
        
        if size_bytes > max_bytes:
            errors.append(
                f"文件过大 (最大 {max_size_mb} MB，当前 {size_bytes / 1024 / 1024:.2f} MB)"
            )
        
        return ValidationResult(
            valid=len(errors) == 0,
            errors=errors,
            warnings=[],
            sanitized_value=size_bytes
        )
    
    def sanitize_for_json(self, obj: Any) -> Any:
        """
        为JSON序列化清理对象
        防止特殊字符问题
        """
        if isinstance(obj, str):
            return self.sanitize_html(obj)
        elif isinstance(obj, dict):
            return {k: self.sanitize_for_json(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [self.sanitize_for_json(v) for v in obj]
        elif isinstance(obj, (int, float, bool, type(None))):
            return obj
        else:
            return str(obj)


security_validator = SecurityValidator()


def validate_input(
    value: Any,
    validator_type: str = "string",
    **kwargs
) -> ValidationResult:
    """
    便捷验证函数
    """
    validators = {
        "string": security_validator.validate_string,
        "email": security_validator.validate_email,
        "username": security_validator.validate_username,
        "phone": security_validator.validate_phone,
        "url": security_validator.validate_url,
        "filename": security_validator.validate_filename,
    }
    
    validator = validators.get(validator_type)
    if validator:
        return validator(value, **kwargs)
    
    return ValidationResult(
        valid=False,
        errors=[f"未知的验证类型: {validator_type}"],
        warnings=[]
    )
