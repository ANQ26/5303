"""
接口限流服务
API Rate Limiting Service
"""

import time
import hashlib
from dataclasses import dataclass, field
from typing import Dict, Optional, List
from collections import defaultdict
from datetime import datetime, timedelta


@dataclass
class RateLimitRecord:
    """限流记录"""
    key: str
    requests: List[float] = field(default_factory=list)
    blocked_until: float = 0.0
    violation_count: int = 0


@dataclass
class RateLimitConfig:
    """限流配置"""
    name: str
    requests_per_window: int
    window_seconds: int
    block_duration_seconds: int = 0
    description: str = ""


class RateLimiter:
    """
    限流器 - 滑动窗口算法
    支持IP级限流和用户级限流
    """
    
    def __init__(self):
        self._records: Dict[str, RateLimitRecord] = {}
        self._configs: Dict[str, RateLimitConfig] = {}
        
        self._initialize_default_configs()
        self._last_cleanup = time.time()
    
    def _initialize_default_configs(self):
        """初始化默认限流配置"""
        
        self._configs["ip_heavy"] = RateLimitConfig(
            name="ip_heavy",
            requests_per_window=10,
            window_seconds=60,
            block_duration_seconds=300,
            description="IP高频接口限流 (10次/分钟)"
        )
        
        self._configs["ip_light"] = RateLimitConfig(
            name="ip_light",
            requests_per_window=60,
            window_seconds=60,
            block_duration_seconds=60,
            description="IP普通接口限流 (60次/分钟)"
        )
        
        self._configs["ip_login"] = RateLimitConfig(
            name="ip_login",
            requests_per_window=5,
            window_seconds=60,
            block_duration_seconds=600,
            description="登录接口限流 (5次/分钟，失败锁定10分钟)"
        )
        
        self._configs["user_chat"] = RateLimitConfig(
            name="user_chat",
            requests_per_window=100,
            window_seconds=60,
            block_duration_seconds=60,
            description="用户聊天限流 (100次/分钟)"
        )
        
        self._configs["user_upload"] = RateLimitConfig(
            name="user_upload",
            requests_per_window=10,
            window_seconds=60,
            block_duration_seconds=120,
            description="用户上传限流 (10次/分钟)"
        )
        
        self._configs["user_heavy"] = RateLimitConfig(
            name="user_heavy",
            requests_per_window=30,
            window_seconds=60,
            block_duration_seconds=60,
            description="用户重操作限流 (30次/分钟)"
        )
    
    def _cleanup_expired_records(self):
        """清理过期记录"""
        now = time.time()
        
        if now - self._last_cleanup < 60:
            return
        
        expired_keys = []
        for key, record in self._records.items():
            if record.blocked_until > now:
                continue
            
            if not record.requests:
                expired_keys.append(key)
            else:
                oldest_request = min(record.requests)
                max_window = max(c.window_seconds for c in self._configs.values())
                if now - oldest_request > max_window * 2:
                    expired_keys.append(key)
        
        for key in expired_keys:
            del self._records[key]
        
        self._last_cleanup = now
    
    def _get_ip_key(self, ip: str) -> str:
        """获取IP限流键"""
        return f"ip:{ip}"
    
    def _get_user_key(self, user_id: str) -> str:
        """获取用户限流键"""
        return f"user:{user_id}"
    
    def _get_combined_key(self, config_name: str, identifier: str) -> str:
        """获取组合键"""
        return f"{config_name}:{identifier}"
    
    def check_rate_limit(
        self,
        config_name: str,
        identifier: str,
        consume: bool = True
    ) -> tuple[bool, dict]:
        """
        检查限流
        
        Args:
            config_name: 限流配置名称
            identifier: 标识符 (IP或用户ID)
            consume: 是否消耗一次请求计数
            
        Returns:
            (是否允许, 详细信息)
        """
        self._cleanup_expired_records()
        
        config = self._configs.get(config_name)
        if not config:
            return True, {"error": "unknown_config"}
        
        key = self._get_combined_key(config_name, identifier)
        now = time.time()
        
        record = self._records.get(key)
        if not record:
            record = RateLimitRecord(key=key)
            self._records[key] = record
        
        if record.blocked_until > now:
            remaining_seconds = int(record.blocked_until - now)
            return False, {
                "error": "blocked",
                "blocked_until": record.blocked_until,
                "remaining_seconds": remaining_seconds,
                "violation_count": record.violation_count
            }
        
        window_start = now - config.window_seconds
        record.requests = [t for t in record.requests if t > window_start]
        
        current_count = len(record.requests)
        remaining = config.requests_per_window - current_count
        
        if current_count >= config.requests_per_window:
            if config.block_duration_seconds > 0:
                record.blocked_until = now + config.block_duration_seconds
                record.violation_count += 1
            
            return False, {
                "error": "rate_limit_exceeded",
                "limit": config.requests_per_window,
                "window_seconds": config.window_seconds,
                "retry_after": int(window_start + config.window_seconds - now) + 1
            }
        
        if consume:
            record.requests.append(now)
        
        reset_time = int(window_start + config.window_seconds)
        
        return True, {
            "limit": config.requests_per_window,
            "remaining": max(0, remaining - (1 if consume else 0)),
            "reset": reset_time,
            "window_seconds": config.window_seconds
        }
    
    def check_ip_rate_limit(
        self,
        ip: str,
        config_name: str = "ip_light",
        consume: bool = True
    ) -> tuple[bool, dict]:
        """检查IP限流"""
        return self.check_rate_limit(config_name, ip, consume)
    
    def check_user_rate_limit(
        self,
        user_id: str,
        config_name: str = "user_chat",
        consume: bool = True
    ) -> tuple[bool, dict]:
        """检查用户限流"""
        return self.check_rate_limit(config_name, user_id, consume)
    
    def check_dual_rate_limit(
        self,
        ip: str,
        user_id: Optional[str],
        ip_config: str = "ip_light",
        user_config: str = "user_chat"
    ) -> tuple[bool, dict]:
        """
        双重限流检查 (IP + 用户)
        两者都通过才算通过
        """
        ip_allowed, ip_info = self.check_ip_rate_limit(ip, ip_config)
        if not ip_allowed:
            ip_info["check_type"] = "ip"
            return False, ip_info
        
        if user_id:
            user_allowed, user_info = self.check_user_rate_limit(user_id, user_config)
            if not user_allowed:
                user_info["check_type"] = "user"
                return False, user_info
            
            return True, {
                "ip": ip_info,
                "user": user_info
            }
        
        return True, {"ip": ip_info}
    
    def reset_limit(self, config_name: str, identifier: str) -> bool:
        """重置指定限流"""
        key = self._get_combined_key(config_name, identifier)
        if key in self._records:
            del self._records[key]
            return True
        return False
    
    def get_stats(self) -> dict:
        """获取限流统计"""
        self._cleanup_expired_records()
        
        blocked_count = sum(
            1 for r in self._records.values()
            if r.blocked_until > time.time()
        )
        
        total_violations = sum(
            r.violation_count for r in self._records.values()
        )
        
        return {
            "total_records": len(self._records),
            "blocked_count": blocked_count,
            "total_violations": total_violations,
            "configs": {
                name: {
                    "requests_per_window": c.requests_per_window,
                    "window_seconds": c.window_seconds,
                    "block_duration": c.block_duration_seconds
                }
                for name, c in self._configs.items()
            }
        }


rate_limiter = RateLimiter()
