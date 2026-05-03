"""
用户认证与权限模块
User Authentication & Authorization Module
"""

import os
import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Optional, Dict, Any
from dataclasses import dataclass, field
from enum import Enum

try:
    from passlib.context import CryptContext
    HAS_PASSLIB = True
except ImportError:
    HAS_PASSLIB = False

try:
    from jose import JWTError, jwt
    HAS_JOSE = True
except ImportError:
    HAS_JOSE = False

from backend.app.config import settings


class UserRole(str, Enum):
    """用户角色枚举"""
    ADMIN = "admin"
    TEACHER = "teacher"
    STUDENT = "student"
    GUEST = "guest"


@dataclass
class User:
    """用户数据模型"""
    id: str
    username: str
    email: str
    hashed_password: str
    role: UserRole = UserRole.STUDENT
    is_active: bool = True
    created_at: datetime = field(default_factory=datetime.now)
    last_login: Optional[datetime] = None
    profile: Dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "username": self.username,
            "email": self.email,
            "role": self.role.value,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat(),
            "last_login": self.last_login.isoformat() if self.last_login else None,
            "profile": self.profile
        }


class AuthService:
    """认证服务"""
    
    def __init__(self):
        self._initialized = False
        self._users: Dict[str, User] = {}
        self._username_index: Dict[str, str] = {}
        self._email_index: Dict[str, str] = {}
        
        self._secret_key = os.getenv(
            "JWT_SECRET_KEY",
            secrets.token_hex(32)
        )
        self._algorithm = os.getenv("JWT_ALGORITHM", "HS256")
        self._access_token_expire_minutes = int(
            os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60")
        )
        self._refresh_token_expire_days = int(
            os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "7")
        )
        
        if HAS_PASSLIB:
            self._pwd_context = CryptContext(
                schemes=["bcrypt"],
                deprecated="auto"
            )
        else:
            self._pwd_context = None
    
    def initialize(self) -> bool:
        """初始化认证服务"""
        if self._initialized:
            return True
        
        if not HAS_PASSLIB:
            print("警告: passlib未安装，密码安全功能受限")
            print("请安装: pip install passlib[bcrypt]")
        
        if not HAS_JOSE:
            print("警告: python-jose未安装，JWT功能受限")
            print("请安装: pip install python-jose[cryptography]")
        
        self._create_default_admin()
        
        self._initialized = True
        return True
    
    def _create_default_admin(self):
        """创建默认管理员账户"""
        admin_username = os.getenv("ADMIN_USERNAME", "admin")
        admin_password = os.getenv("ADMIN_PASSWORD", "admin123")
        admin_email = os.getenv("ADMIN_EMAIL", "admin@example.com")
        
        if admin_username not in self._username_index:
            self.create_user(
                username=admin_username,
                email=admin_email,
                password=admin_password,
                role=UserRole.ADMIN
            )
            print(f"[Auth] 默认管理员账户已创建: {admin_username}")
    
    def _hash_password_fallback(self, password: str) -> str:
        """备用密码哈希（当passlib不可用时）"""
        salt = secrets.token_hex(16)
        password_hash = hashlib.pbkdf2_hmac(
            'sha256',
            password.encode('utf-8'),
            salt.encode('utf-8'),
            100000
        )
        return f"pbkdf2:{salt}:{password_hash.hex()}"
    
    def _verify_password_fallback(self, password: str, hashed: str) -> bool:
        """备用密码验证"""
        if hashed.startswith("pbkdf2:"):
            parts = hashed.split(":")
            if len(parts) != 3:
                return False
            salt = parts[1]
            stored_hash = parts[2]
            
            password_hash = hashlib.pbkdf2_hmac(
                'sha256',
                password.encode('utf-8'),
                salt.encode('utf-8'),
                100000
            )
            return secrets.compare_digest(stored_hash, password_hash.hex())
        return False
    
    def hash_password(self, password: str) -> str:
        """哈希密码"""
        if HAS_PASSLIB and self._pwd_context:
            return self._pwd_context.hash(password)
        return self._hash_password_fallback(password)
    
    def verify_password(self, password: str, hashed_password: str) -> bool:
        """验证密码"""
        if HAS_PASSLIB and self._pwd_context:
            if hashed_password.startswith("pbkdf2:"):
                return self._verify_password_fallback(password, hashed_password)
            return self._pwd_context.verify(password, hashed_password)
        return self._verify_password_fallback(password, hashed_password)
    
    def create_user(
        self,
        username: str,
        email: str,
        password: str,
        role: UserRole = UserRole.STUDENT
    ) -> Optional[User]:
        """创建新用户"""
        username_lower = username.lower()
        email_lower = email.lower()
        
        if username_lower in self._username_index:
            return None
        
        if email_lower in self._email_index:
            return None
        
        user_id = f"user_{secrets.token_hex(16)}"
        hashed_password = self.hash_password(password)
        
        user = User(
            id=user_id,
            username=username_lower,
            email=email_lower,
            hashed_password=hashed_password,
            role=role
        )
        
        self._users[user_id] = user
        self._username_index[username_lower] = user_id
        self._email_index[email_lower] = user_id
        
        return user
    
    def get_user_by_id(self, user_id: str) -> Optional[User]:
        """根据ID获取用户"""
        return self._users.get(user_id)
    
    def get_user_by_username(self, username: str) -> Optional[User]:
        """根据用户名获取用户"""
        user_id = self._username_index.get(username.lower())
        if user_id:
            return self._users.get(user_id)
        return None
    
    def get_user_by_email(self, email: str) -> Optional[User]:
        """根据邮箱获取用户"""
        user_id = self._email_index.get(email.lower())
        if user_id:
            return self._users.get(user_id)
        return None
    
    def authenticate_user(
        self,
        username_or_email: str,
        password: str
    ) -> Optional[User]:
        """验证用户凭据"""
        user = self.get_user_by_username(username_or_email)
        if not user:
            user = self.get_user_by_email(username_or_email)
        
        if not user:
            return None
        
        if not self.verify_password(password, user.hashed_password):
            return None
        
        if not user.is_active:
            return None
        
        user.last_login = datetime.now()
        return user
    
    def create_access_token(
        self,
        user_id: str,
        expires_delta: Optional[timedelta] = None
    ) -> str:
        """创建访问令牌"""
        if expires_delta:
            expire = datetime.utcnow() + expires_delta
        else:
            expire = datetime.utcnow() + timedelta(
                minutes=self._access_token_expire_minutes
            )
        
        to_encode = {
            "sub": user_id,
            "type": "access",
            "exp": expire,
            "iat": datetime.utcnow()
        }
        
        if HAS_JOSE:
            return jwt.encode(to_encode, self._secret_key, algorithm=self._algorithm)
        else:
            import json
            import base64
            payload = base64.urlsafe_b64encode(
                json.dumps(to_encode).encode()
            ).decode()
            signature = hashlib.sha256(
                f"{payload}{self._secret_key}".encode()
            ).hexdigest()
            return f"{payload}.{signature}"
    
    def create_refresh_token(self, user_id: str) -> str:
        """创建刷新令牌"""
        expire = datetime.utcnow() + timedelta(days=self._refresh_token_expire_days)
        
        to_encode = {
            "sub": user_id,
            "type": "refresh",
            "exp": expire,
            "iat": datetime.utcnow()
        }
        
        if HAS_JOSE:
            return jwt.encode(to_encode, self._secret_key, algorithm=self._algorithm)
        else:
            import json
            import base64
            payload = base64.urlsafe_b64encode(
                json.dumps(to_encode).encode()
            ).decode()
            signature = hashlib.sha256(
                f"{payload}{self._secret_key}".encode()
            ).hexdigest()
            return f"{payload}.{signature}"
    
    def decode_token(self, token: str) -> Optional[Dict[str, Any]]:
        """解码令牌"""
        try:
            if HAS_JOSE:
                payload = jwt.decode(
                    token,
                    self._secret_key,
                    algorithms=[self._algorithm]
                )
                return payload
            else:
                import json
                import base64
                
                if '.' not in token:
                    return None
                
                payload_b64, signature = token.rsplit('.', 1)
                
                expected_signature = hashlib.sha256(
                    f"{payload_b64}{self._secret_key}".encode()
                ).hexdigest()
                
                if not secrets.compare_digest(signature, expected_signature):
                    return None
                
                try:
                    padding = 4 - len(payload_b64) % 4
                    if padding != 4:
                        payload_b64 += '=' * padding
                    payload = json.loads(
                        base64.urlsafe_b64decode(payload_b64).decode()
                    )
                except:
                    return None
                
                exp = payload.get("exp")
                if exp and datetime.utcnow() > datetime.fromtimestamp(exp):
                    return None
                
                return payload
                
        except JWTError:
            return None
        except Exception:
            return None
    
    def get_user_from_token(self, token: str, token_type: str = "access") -> Optional[User]:
        """从令牌获取用户"""
        payload = self.decode_token(token)
        
        if not payload:
            return None
        
        if payload.get("type") != token_type:
            return None
        
        user_id = payload.get("sub")
        if not user_id:
            return None
        
        return self.get_user_by_id(user_id)
    
    def update_user_password(
        self,
        user_id: str,
        old_password: str,
        new_password: str
    ) -> bool:
        """更新用户密码"""
        user = self.get_user_by_id(user_id)
        if not user:
            return False
        
        if not self.verify_password(old_password, user.hashed_password):
            return False
        
        user.hashed_password = self.hash_password(new_password)
        return True
    
    def update_user_profile(
        self,
        user_id: str,
        profile_updates: Dict[str, Any]
    ) -> bool:
        """更新用户资料"""
        user = self.get_user_by_id(user_id)
        if not user:
            return False
        
        allowed_keys = {"display_name", "avatar", "preferences", "language"}
        for key, value in profile_updates.items():
            if key in allowed_keys:
                user.profile[key] = value
        
        return True
    
    def deactivate_user(self, user_id: str) -> bool:
        """停用用户"""
        user = self.get_user_by_id(user_id)
        if not user:
            return False
        
        user.is_active = False
        return True
    
    def list_users(
        self,
        skip: int = 0,
        limit: int = 100,
        role_filter: Optional[UserRole] = None
    ) -> tuple[list[User], int]:
        """列出用户"""
        users = list(self._users.values())
        
        if role_filter:
            users = [u for u in users if u.role == role_filter]
        
        total = len(users)
        users = users[skip:skip + limit]
        
        return users, total


auth_service = AuthService()
