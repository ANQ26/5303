"""
认证API路由
Authentication API Routes
"""

import uuid
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, HTTPException, Depends, Request, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field, validator, EmailStr
from enum import Enum

from backend.app.config import settings
from backend.app.services import (
    auth_service,
    rate_limiter,
    app_logger,
    ErrorCode,
    log_and_create_error,
    UserRole
)


router = APIRouter(prefix="/api/auth", tags=["Authentication"])

security = HTTPBearer(auto_error=False)


class TokenType(str, Enum):
    BEARER = "bearer"


class RegisterRequest(BaseModel):
    """注册请求"""
    username: str = Field(..., min_length=3, max_length=50, description="用户名")
    email: EmailStr = Field(..., description="邮箱地址")
    password: str = Field(..., min_length=8, max_length=128, description="密码")
    confirm_password: str = Field(..., description="确认密码")
    
    @validator('username')
    def validate_username(cls, v):
        import re
        if not re.match(r'^[a-zA-Z0-9_]+$', v):
            raise ValueError('用户名只能包含字母、数字和下划线')
        return v.lower()
    
    @validator('password')
    def validate_password(cls, v):
        if len(v) < 8:
            raise ValueError('密码长度至少8位')
        return v
    
    @validator('confirm_password')
    def passwords_match(cls, v, values):
        if 'password' in values and v != values['password']:
            raise ValueError('两次输入的密码不一致')
        return v


class LoginRequest(BaseModel):
    """登录请求"""
    username: str = Field(..., description="用户名或邮箱")
    password: str = Field(..., description="密码")


class TokenResponse(BaseModel):
    """令牌响应"""
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: dict


class UserResponse(BaseModel):
    """用户响应"""
    id: str
    username: str
    email: str
    role: str
    is_active: bool
    created_at: str
    last_login: Optional[str] = None


class ChangePasswordRequest(BaseModel):
    """修改密码请求"""
    old_password: str = Field(..., description="旧密码")
    new_password: str = Field(..., min_length=8, description="新密码")
    confirm_password: str = Field(..., description="确认密码")
    
    @validator('confirm_password')
    def passwords_match(cls, v, values):
        if 'new_password' in values and v != values['new_password']:
            raise ValueError('两次输入的密码不一致')
        return v


class RefreshTokenRequest(BaseModel):
    """刷新令牌请求"""
    refresh_token: str = Field(..., description="刷新令牌")


async def get_current_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security)
) -> dict:
    """
    获取当前用户依赖
    用于需要认证的接口
    """
    request_id = str(uuid.uuid4())
    client_ip = request.client.host if request.client else "unknown"
    
    if not credentials:
        error_detail = log_and_create_error(
            code=ErrorCode.AUTH_TOKEN_INVALID,
            message="未提供认证令牌",
            user_message="请先登录",
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=error_detail.to_dict()
        )
    
    token = credentials.credentials
    
    user = auth_service.get_user_from_token(token, "access")
    
    if not user:
        error_detail = log_and_create_error(
            code=ErrorCode.AUTH_TOKEN_EXPIRED,
            user_message="登录已过期，请重新登录",
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=error_detail.to_dict()
        )
    
    if not user.is_active:
        error_detail = log_and_create_error(
            code=ErrorCode.AUTH_USER_INACTIVE,
            user_message="账户已被停用",
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=error_detail.to_dict()
        )
    
    return user.to_dict()


def get_current_user_optional(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security)
) -> Optional[dict]:
    """
    获取当前用户（可选）
    用于不需要强制登录但需要用户信息的接口
    """
    if not credentials:
        return None
    
    token = credentials.credentials
    user = auth_service.get_user_from_token(token, "access")
    
    if not user or not user.is_active:
        return None
    
    return user.to_dict()


def require_role(*roles: UserRole):
    """
    角色权限检查装饰器工厂
    使用示例: 
    user = Depends(require_role(UserRole.ADMIN, UserRole.TEACHER))
    """
    async def role_checker(
        request: Request,
        user: dict = Depends(get_current_user)
    ) -> dict:
        user_role = user.get("role")
        if user_role not in [r.value for r in roles]:
            error_detail = log_and_create_error(
                code=ErrorCode.AUTH_PERMISSION_DENIED,
                message=f"需要角色: {[r.value for r in roles]}, 当前角色: {user_role}",
                user_message="权限不足，无法执行此操作",
                request_id=str(uuid.uuid4())
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=error_detail.to_dict()
            )
        return user
    
    return role_checker


@router.post("/register", response_model=UserResponse)
async def register(
    request: Request,
    data: RegisterRequest
):
    """
    用户注册
    
    权限: 公开
    限流: 5次/分钟/IP
    """
    request_id = str(uuid.uuid4())
    client_ip = request.client.host if request.client else "unknown"
    
    start_time = datetime.now()
    
    allowed, limit_info = rate_limiter.check_ip_rate_limit(client_ip, "ip_heavy")
    if not allowed:
        error_detail = log_and_create_error(
            code=ErrorCode.RATE_LIMIT_EXCEEDED,
            details=limit_info,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=error_detail.to_dict()
        )
    
    try:
        existing_user = auth_service.get_user_by_username(data.username)
        if existing_user:
            error_detail = log_and_create_error(
                code=ErrorCode.VALIDATION_ERROR,
                message=f"用户名 '{data.username}' 已存在",
                user_message="用户名已被注册",
                details={"field": "username"},
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=error_detail.to_dict()
            )
        
        existing_email = auth_service.get_user_by_email(data.email)
        if existing_email:
            error_detail = log_and_create_error(
                code=ErrorCode.VALIDATION_ERROR,
                message=f"邮箱 '{data.email}' 已注册",
                user_message="该邮箱已被注册",
                details={"field": "email"},
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=error_detail.to_dict()
            )
        
        user = auth_service.create_user(
            username=data.username,
            email=data.email,
            password=data.password,
            role=UserRole.STUDENT
        )
        
        if not user:
            error_detail = log_and_create_error(
                code=ErrorCode.INTERNAL_ERROR,
                message="用户创建失败",
                user_message="注册失败，请稍后重试",
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=error_detail.to_dict()
            )
        
        duration = (datetime.now() - start_time).total_seconds() * 1000
        app_logger.log_access(
            method="POST",
            path="/api/auth/register",
            status_code=200,
            duration_ms=duration,
            client_ip=client_ip,
            user_id=user.id,
            request_id=request_id
        )
        
        return UserResponse(
            id=user.id,
            username=user.username,
            email=user.email,
            role=user.role.value,
            is_active=user.is_active,
            created_at=user.created_at.isoformat(),
            last_login=user.last_login.isoformat() if user.last_login else None
        )
        
    except HTTPException:
        duration = (datetime.now() - start_time).total_seconds() * 1000
        app_logger.log_access(
            method="POST",
            path="/api/auth/register",
            status_code=400,
            duration_ms=duration,
            client_ip=client_ip,
            request_id=request_id
        )
        raise
    except Exception as e:
        error_detail = log_and_create_error(
            code=ErrorCode.INTERNAL_ERROR,
            message=str(e),
            exception=e,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_detail.to_dict()
        )


@router.post("/login", response_model=TokenResponse)
async def login(
    request: Request,
    data: LoginRequest
):
    """
    用户登录
    
    权限: 公开
    限流: 5次/分钟/IP (失败会增加锁定时间)
    """
    request_id = str(uuid.uuid4())
    client_ip = request.client.host if request.client else "unknown"
    
    start_time = datetime.now()
    
    allowed, limit_info = rate_limiter.check_ip_rate_limit(client_ip, "ip_login")
    if not allowed:
        if limit_info.get("error") == "blocked":
            error_detail = log_and_create_error(
                code=ErrorCode.RATE_LIMIT_BLOCKED,
                user_message=f"登录失败次数过多，请在 {limit_info.get('remaining_seconds', 600)} 秒后重试",
                details=limit_info,
                request_id=request_id
            )
        else:
            error_detail = log_and_create_error(
                code=ErrorCode.RATE_LIMIT_EXCEEDED,
                user_message="登录请求过于频繁，请稍后再试",
                details=limit_info,
                request_id=request_id
            )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=error_detail.to_dict()
        )
    
    try:
        user = auth_service.authenticate_user(
            username_or_email=data.username,
            password=data.password
        )
        
        if not user:
            error_detail = log_and_create_error(
                code=ErrorCode.AUTH_INVALID_CREDENTIALS,
                user_message="用户名或密码错误",
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=error_detail.to_dict()
            )
        
        access_token = auth_service.create_access_token(user.id)
        refresh_token = auth_service.create_refresh_token(user.id)
        
        duration = (datetime.now() - start_time).total_seconds() * 1000
        app_logger.log_access(
            method="POST",
            path="/api/auth/login",
            status_code=200,
            duration_ms=duration,
            client_ip=client_ip,
            user_id=user.id,
            request_id=request_id
        )
        
        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            expires_in=60 * 60,
            user=user.to_dict()
        )
        
    except HTTPException:
        duration = (datetime.now() - start_time).total_seconds() * 1000
        app_logger.log_access(
            method="POST",
            path="/api/auth/login",
            status_code=401,
            duration_ms=duration,
            client_ip=client_ip,
            request_id=request_id
        )
        raise


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(
    request: Request,
    data: RefreshTokenRequest
):
    """
    刷新访问令牌
    
    权限: 已登录用户
    """
    request_id = str(uuid.uuid4())
    client_ip = request.client.host if request.client else "unknown"
    
    try:
        user = auth_service.get_user_from_token(data.refresh_token, "refresh")
        
        if not user or not user.is_active:
            error_detail = log_and_create_error(
                code=ErrorCode.AUTH_TOKEN_INVALID,
                user_message="无效的刷新令牌",
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=error_detail.to_dict()
            )
        
        access_token = auth_service.create_access_token(user.id)
        refresh_token = auth_service.create_refresh_token(user.id)
        
        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            expires_in=60 * 60,
            user=user.to_dict()
        )
        
    except HTTPException:
        raise
    except Exception as e:
        error_detail = log_and_create_error(
            code=ErrorCode.INTERNAL_ERROR,
            message=str(e),
            exception=e,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_detail.to_dict()
        )


@router.get("/me", response_model=UserResponse)
async def get_current_user_info(
    request: Request,
    user: dict = Depends(get_current_user)
):
    """
    获取当前用户信息
    
    权限: 已登录用户
    """
    return UserResponse(
        id=user["id"],
        username=user["username"],
        email=user["email"],
        role=user["role"],
        is_active=user["is_active"],
        created_at=user["created_at"],
        last_login=user.get("last_login")
    )


@router.post("/change-password")
async def change_password(
    request: Request,
    data: ChangePasswordRequest,
    user: dict = Depends(get_current_user)
):
    """
    修改密码
    
    权限: 已登录用户
    限流: 3次/小时/用户
    """
    request_id = str(uuid.uuid4())
    user_id = user["id"]
    
    allowed, limit_info = rate_limiter.check_user_rate_limit(user_id, "user_heavy")
    if not allowed:
        error_detail = log_and_create_error(
            code=ErrorCode.RATE_LIMIT_EXCEEDED,
            user_message="操作过于频繁，请稍后再试",
            details=limit_info,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=error_detail.to_dict()
        )
    
    success = auth_service.update_user_password(
        user_id=user_id,
        old_password=data.old_password,
        new_password=data.new_password
    )
    
    if not success:
        error_detail = log_and_create_error(
            code=ErrorCode.AUTH_PASSWORD_INCORRECT,
            user_message="原密码错误",
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error_detail.to_dict()
        )
    
    app_logger.log_info(
        f"用户 {user['username']} 密码修改成功",
        {"user_id": user_id, "request_id": request_id}
    )
    
    return {
        "success": True,
        "message": "密码修改成功"
    }


@router.get("/users")
async def list_users(
    request: Request,
    skip: int = 0,
    limit: int = 100,
    admin: dict = Depends(require_role(UserRole.ADMIN))
):
    """
    列出所有用户
    
    权限: 管理员
    """
    request_id = str(uuid.uuid4())
    
    users, total = auth_service.list_users(skip=skip, limit=limit)
    
    return {
        "total": total,
        "skip": skip,
        "limit": limit,
        "users": [user.to_dict() for user in users]
    }


@router.post("/users/{user_id}/deactivate")
async def deactivate_user(
    user_id: str,
    request: Request,
    admin: dict = Depends(require_role(UserRole.ADMIN))
):
    """
    停用用户
    
    权限: 管理员
    """
    request_id = str(uuid.uuid4())
    
    if user_id == admin["id"]:
        error_detail = log_and_create_error(
            code=ErrorCode.VALIDATION_ERROR,
            user_message="不能停用自己的账户",
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error_detail.to_dict()
        )
    
    success = auth_service.deactivate_user(user_id)
    
    if not success:
        error_detail = log_and_create_error(
            code=ErrorCode.AUTH_USER_NOT_FOUND,
            user_message="用户不存在",
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=error_detail.to_dict()
        )
    
    return {
        "success": True,
        "message": "用户已停用"
    }
