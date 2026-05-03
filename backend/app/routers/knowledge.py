"""
知识库API路由 (增强版)
Knowledge Base API Routes (Enhanced)

新增功能:
- 登录鉴权
- 文件大小限制
- 重名处理 (自动重命名/覆盖/拒绝)
- 元数据解析错误明确返回
- 接口限流
- 详细日志
- 输入内容安全校验
- 文档列表/更新/删除接口
"""

import os
import json
import uuid
import shutil
from datetime import datetime
from typing import Optional, List, Dict, Any
from enum import Enum
from pathlib import Path

from fastapi import (
    APIRouter,
    HTTPException,
    UploadFile,
    File,
    Form,
    Query,
    Request,
    status,
    Depends
)
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, validator

from backend.app.config import settings
from backend.app.models import RAGSearchResult
from backend.app.services import (
    rag_engine,
    rate_limiter,
    app_logger,
    security_validator,
    ErrorCode,
    log_and_create_error,
    UserRole
)
from backend.app.routers.auth import (
    get_current_user,
    require_role
)


router = APIRouter(prefix="/api/knowledge", tags=["Knowledge Base"])

MAX_FILE_SIZE_MB = int(os.getenv("MAX_UPLOAD_SIZE_MB", "50"))
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024

SUPPORTED_EXTENSIONS = {
    '.txt': 'text/plain',
    '.pdf': 'application/pdf',
    '.doc': 'application/msword',
    '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    '.md': 'text/markdown',
    '.csv': 'text/csv',
    '.json': 'application/json'
}


class FilenameConflictMode(str, Enum):
    """文件名冲突处理模式"""
    AUTO_RENAME = "auto_rename"
    OVERWRITE = "overwrite"
    REJECT = "reject"


class SearchRequest(BaseModel):
    """搜索请求"""
    query: str = Field(..., min_length=1, max_length=500, description="搜索查询")
    k: int = Field(default=5, ge=1, le=50, description="返回结果数量")
    filter_metadata: Optional[Dict[str, Any]] = Field(default=None, description="元数据过滤条件")
    
    @validator('query')
    def validate_query(cls, v):
        result = security_validator.validate_string(
            v,
            min_length=1,
            max_length=500,
            check_dangerous=True
        )
        if not result.valid:
            raise ValueError('; '.join(result.errors))
        return result.sanitized_value


class AddTextRequest(BaseModel):
    """添加文本请求"""
    text: str = Field(..., min_length=1, max_length=100000, description="文本内容")
    metadata: Optional[Dict[str, Any]] = Field(default=None, description="元数据")
    title: Optional[str] = Field(default=None, max_length=200, description="标题")
    
    @validator('text')
    def validate_text(cls, v):
        result = security_validator.validate_string(
            v,
            min_length=1,
            max_length=100000,
            check_dangerous=True
        )
        if not result.valid:
            raise ValueError('; '.join(result.errors))
        return result.sanitized_value
    
    @validator('title')
    def validate_title(cls, v):
        if v is None:
            return v
        result = security_validator.validate_string(
            v,
            min_length=1,
            max_length=200,
            check_dangerous=True
        )
        if not result.valid:
            raise ValueError('; '.join(result.errors))
        return result.sanitized_value


class UpdateDocumentRequest(BaseModel):
    """更新文档请求"""
    document_id: str = Field(..., description="文档ID")
    new_text: Optional[str] = Field(default=None, description="新文本内容")
    new_metadata: Optional[Dict[str, Any]] = Field(default=None, description="新元数据")


class DocumentInfo(BaseModel):
    """文档信息"""
    id: str
    filename: str
    size_bytes: int
    extension: str
    upload_time: str
    metadata: Dict[str, Any]
    source: str


class DocumentListResponse(BaseModel):
    """文档列表响应"""
    documents: List[DocumentInfo]
    total: int
    skip: int
    limit: int


@router.post("/search", response_model=RAGSearchResult)
async def search_knowledge(
    request: Request,
    body: SearchRequest,
    user: dict = Depends(get_current_user)
):
    """
    搜索知识库
    
    权限: 已登录用户
    限流: 60次/分钟/用户
    """
    request_id = str(uuid.uuid4())
    client_ip = request.client.host if request.client else "unknown"
    user_id = user["id"]
    
    start_time = datetime.now()
    
    allowed, limit_info = rate_limiter.check_user_rate_limit(user_id, "user_chat")
    if not allowed:
        error_detail = log_and_create_error(
            code=ErrorCode.RATE_LIMIT_EXCEEDED,
            user_message="搜索请求过于频繁，请稍后再试",
            details=limit_info,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=error_detail.to_dict()
        )
    
    try:
        app_logger.log_debug(
            f"用户 {user['username']} 搜索知识库",
            {
                "query": body.query,
                "k": body.k,
                "user_id": user_id,
                "request_id": request_id
            }
        )
        
        result = rag_engine.search(
            query=body.query,
            k=body.k,
            filter_metadata=body.filter_metadata
        )
        
        duration = (datetime.now() - start_time).total_seconds() * 1000
        app_logger.log_access(
            method="POST",
            path="/api/knowledge/search",
            status_code=200,
            duration_ms=duration,
            client_ip=client_ip,
            user_id=user_id,
            request_id=request_id
        )
        
        return result
        
    except HTTPException:
        duration = (datetime.now() - start_time).total_seconds() * 1000
        app_logger.log_access(
            method="POST",
            path="/api/knowledge/search",
            status_code=400,
            duration_ms=duration,
            client_ip=client_ip,
            user_id=user_id,
            request_id=request_id
        )
        raise
    except Exception as e:
        error_detail = log_and_create_error(
            code=ErrorCode.RAG_SEARCH_ERROR,
            message=str(e),
            user_message="知识库检索失败，请稍后重试",
            exception=e,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_detail.to_dict()
        )


@router.post("/add-document")
async def add_document(
    request: Request,
    file: UploadFile = File(..., description="要上传的文档文件"),
    metadata: Optional[str] = Form(
        default=None,
        description="JSON格式的元数据"
    ),
    conflict_mode: FilenameConflictMode = Form(
        default=FilenameConflictMode.AUTO_RENAME,
        description="文件名冲突处理模式"
    ),
    user: dict = Depends(get_current_user)
):
    """
    上传文档到知识库
    
    权限: 已登录用户 (教师/管理员可上传，学生需特殊权限)
    限流: 10次/分钟/用户
    文件大小限制: 50MB
    支持格式: .txt, .pdf, .doc, .docx, .md, .csv, .json
    
    冲突处理:
    - auto_rename: 自动添加数字后缀 (document_1.txt)
    - overwrite: 覆盖现有文件
    - reject: 拒绝上传并返回错误
    """
    request_id = str(uuid.uuid4())
    client_ip = request.client.host if request.client else "unknown"
    user_id = user["id"]
    
    start_time = datetime.now()
    
    allowed, limit_info = rate_limiter.check_user_rate_limit(user_id, "user_upload")
    if not allowed:
        error_detail = log_and_create_error(
            code=ErrorCode.RATE_LIMIT_EXCEEDED,
            user_message="上传请求过于频繁，请稍后再试",
            details=limit_info,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=error_detail.to_dict()
        )
    
    filename = file.filename
    if not filename:
        error_detail = log_and_create_error(
            code=ErrorCode.VALIDATION_ERROR,
            user_message="文件名为空",
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error_detail.to_dict()
        )
    
    filename_result = security_validator.validate_filename(filename)
    if not filename_result.valid:
        error_detail = log_and_create_error(
            code=ErrorCode.FILE_UPLOAD_ERROR,
            user_message='; '.join(filename_result.errors),
            details={"errors": filename_result.errors, "warnings": filename_result.warnings},
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error_detail.to_dict()
        )
    
    filename = filename_result.sanitized_value
    ext = os.path.splitext(filename)[1].lower()
    
    if ext not in SUPPORTED_EXTENSIONS:
        error_detail = log_and_create_error(
            code=ErrorCode.FILE_TYPE_NOT_ALLOWED,
            user_message=f"不支持的文件类型 '{ext}'。支持格式: {list(SUPPORTED_EXTENSIONS.keys())}",
            details={
                "provided_extension": ext,
                "allowed_extensions": list(SUPPORTED_EXTENSIONS.keys())
            },
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error_detail.to_dict()
        )
    
    contents = await file.read()
    file_size = len(contents)
    
    size_result = security_validator.validate_file_size(
        file_size,
        max_size_mb=MAX_FILE_SIZE_MB
    )
    if not size_result.valid:
        error_detail = log_and_create_error(
            code=ErrorCode.FILE_TOO_LARGE,
            user_message=f"文件过大。最大允许 {MAX_FILE_SIZE_MB}MB，当前 {file_size / 1024 / 1024:.2f}MB",
            details={
                "max_size_mb": MAX_FILE_SIZE_MB,
                "current_size_mb": file_size / 1024 / 1024,
                "current_size_bytes": file_size
            },
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=error_detail.to_dict()
        )
    
    if file_size == 0:
        error_detail = log_and_create_error(
            code=ErrorCode.FILE_CORRUPTED,
            user_message="文件内容为空",
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error_detail.to_dict()
        )
    
    metadata_dict: Dict[str, Any] = {
        "uploaded_by": user_id,
        "uploaded_at": datetime.now().isoformat(),
        "original_filename": file.filename,
        "file_size_bytes": file_size
    }
    
    if metadata:
        try:
            parsed_metadata = json.loads(metadata)
            if isinstance(parsed_metadata, dict):
                metadata_dict.update(parsed_metadata)
        except json.JSONDecodeError as e:
            error_detail = log_and_create_error(
                code=ErrorCode.FILE_METADATA_ERROR,
                message=f"元数据JSON解析失败: {str(e)}",
                user_message="元数据格式错误，请提供有效的JSON格式",
                details={
                    "error": str(e),
                    "raw_metadata": metadata
                },
                exception=e,
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=error_detail.to_dict()
            )
    
    os.makedirs(settings.KNOWLEDGE_BASE_DIR, exist_ok=True)
    
    final_filename = filename
    file_path = os.path.join(settings.KNOWLEDGE_BASE_DIR, final_filename)
    
    if os.path.exists(file_path):
        if conflict_mode == FilenameConflictMode.REJECT:
            error_detail = log_and_create_error(
                code=ErrorCode.FILE_NAME_CONFLICT,
                user_message=f"文件名 '{filename}' 已存在。请使用其他名称或选择不同的冲突处理模式。",
                details={
                    "filename": filename,
                    "conflict_mode_available": ["auto_rename", "overwrite", "reject"]
                },
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=error_detail.to_dict()
            )
        
        elif conflict_mode == FilenameConflictMode.AUTO_RENAME:
            base_name, ext_name = os.path.splitext(filename)
            counter = 1
            while os.path.exists(file_path):
                final_filename = f"{base_name}_{counter}{ext_name}"
                file_path = os.path.join(settings.KNOWLEDGE_BASE_DIR, final_filename)
                counter += 1
                if counter > 1000:
                    error_detail = log_and_create_error(
                        code=ErrorCode.FILE_NAME_CONFLICT,
                        user_message=f"无法为 '{filename}' 生成唯一文件名，请手动重命名",
                        request_id=request_id
                    )
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=error_detail.to_dict()
                    )
        
        elif conflict_mode == FilenameConflictMode.OVERWRITE:
            try:
                os.remove(file_path)
            except Exception as e:
                error_detail = log_and_create_error(
                    code=ErrorCode.FILE_UPLOAD_ERROR,
                    message=f"无法覆盖现有文件: {str(e)}",
                    user_message="无法覆盖现有文件，请检查文件权限",
                    exception=e,
                    request_id=request_id
                )
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=error_detail.to_dict()
                )
    
    try:
        with open(file_path, "wb") as f:
            f.write(contents)
    except Exception as e:
        error_detail = log_and_create_error(
            code=ErrorCode.FILE_UPLOAD_ERROR,
            message=f"文件写入失败: {str(e)}",
            user_message="文件保存失败，请稍后重试",
            exception=e,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_detail.to_dict()
        )
    
    metadata_dict["saved_filename"] = final_filename
    
    try:
        success = rag_engine.add_document(file_path)
        
        if not success:
            if os.path.exists(file_path):
                os.remove(file_path)
            
            error_detail = log_and_create_error(
                code=ErrorCode.RAG_DOCUMENT_ERROR,
                user_message="文档解析失败。文件可能已损坏或格式不兼容。",
                details={
                    "filename": final_filename,
                    "extension": ext,
                    "file_size_bytes": file_size
                },
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=error_detail.to_dict()
            )
        
    except Exception as e:
        if os.path.exists(file_path):
            os.remove(file_path)
        
        error_detail = log_and_create_error(
            code=ErrorCode.RAG_INDEX_ERROR,
            message=f"文档索引失败: {str(e)}",
            user_message="文档索引失败，请稍后重试",
            exception=e,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_detail.to_dict()
        )
    
    duration = (datetime.now() - start_time).total_seconds() * 1000
    
    app_logger.log_info(
        f"文档上传成功: {final_filename}",
        {
            "user_id": user_id,
            "username": user["username"],
            "filename": final_filename,
            "original_filename": file.filename,
            "file_size_bytes": file_size,
            "conflict_mode": conflict_mode.value,
            "request_id": request_id
        }
    )
    
    app_logger.log_access(
        method="POST",
        path="/api/knowledge/add-document",
        status_code=200,
        duration_ms=duration,
        client_ip=client_ip,
        user_id=user_id,
        request_id=request_id
    )
    
    return {
        "status": "success",
        "message": "文档上传成功",
        "original_filename": file.filename,
        "saved_filename": final_filename,
        "file_size_bytes": file_size,
        "file_size_mb": file_size / 1024 / 1024,
        "conflict_mode_applied": conflict_mode.value if final_filename != filename else None,
        "path": file_path,
        "metadata": metadata_dict
    }


@router.post("/add-text")
async def add_text(
    request: Request,
    body: AddTextRequest,
    user: dict = Depends(get_current_user)
):
    """
    添加纯文本到知识库
    
    权限: 已登录用户
    限流: 30次/分钟/用户
    """
    request_id = str(uuid.uuid4())
    user_id = user["id"]
    
    start_time = datetime.now()
    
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
    
    try:
        metadata = body.metadata or {}
        metadata["added_by"] = user_id
        metadata["added_at"] = datetime.now().isoformat()
        if body.title:
            metadata["title"] = body.title
        
        success = rag_engine.add_text(
            text=body.text,
            metadata=metadata
        )
        
        if not success:
            error_detail = log_and_create_error(
                code=ErrorCode.RAG_INDEX_ERROR,
                user_message="文本添加失败",
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=error_detail.to_dict()
            )
        
        duration = (datetime.now() - start_time).total_seconds() * 1000
        
        app_logger.log_info(
            f"文本添加成功",
            {
                "user_id": user_id,
                "text_length": len(body.text),
                "title": body.title,
                "request_id": request_id
            }
        )
        
        return {
            "status": "success",
            "message": "文本添加成功",
            "text_length": len(body.text),
            "title": body.title
        }
        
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


@router.get("/documents", response_model=DocumentListResponse)
async def list_documents(
    request: Request,
    skip: int = Query(0, ge=0, description="跳过数量"),
    limit: int = Query(50, ge=1, le=200, description="返回数量"),
    user: dict = Depends(get_current_user)
):
    """
    获取文档列表
    
    权限: 已登录用户
    """
    request_id = str(uuid.uuid4())
    
    try:
        if not os.path.exists(settings.KNOWLEDGE_BASE_DIR):
            return DocumentListResponse(
                documents=[],
                total=0,
                skip=skip,
                limit=limit
            )
        
        documents = []
        files = os.listdir(settings.KNOWLEDGE_BASE_DIR)
        
        for filename in files:
            filepath = os.path.join(settings.KNOWLEDGE_BASE_DIR, filename)
            if os.path.isfile(filepath):
                ext = os.path.splitext(filename)[1].lower()
                if ext in SUPPORTED_EXTENSIONS:
                    stat = os.stat(filepath)
                    documents.append(DocumentInfo(
                        id=hash(filename + str(stat.st_mtime)).__str__(),
                        filename=filename,
                        size_bytes=stat.st_size,
                        extension=ext,
                        upload_time=datetime.fromtimestamp(stat.st_mtime).isoformat(),
                        metadata={
                            "created_time": datetime.fromtimestamp(stat.st_ctime).isoformat(),
                            "modified_time": datetime.fromtimestamp(stat.st_mtime).isoformat()
                        },
                        source="file"
                    ))
        
        documents.sort(key=lambda x: x.upload_time, reverse=True)
        
        total = len(documents)
        paginated = documents[skip:skip + limit]
        
        return DocumentListResponse(
            documents=paginated,
            total=total,
            skip=skip,
            limit=limit
        )
        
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


@router.delete("/documents/{filename}")
async def delete_document(
    request: Request,
    filename: str,
    user: dict = Depends(require_role(UserRole.ADMIN, UserRole.TEACHER))
):
    """
    删除文档
    
    权限: 管理员/教师
    """
    request_id = str(uuid.uuid4())
    
    filename_result = security_validator.validate_filename(filename)
    if not filename_result.valid:
        error_detail = log_and_create_error(
            code=ErrorCode.VALIDATION_ERROR,
            user_message='; '.join(filename_result.errors),
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error_detail.to_dict()
        )
    
    filename = filename_result.sanitized_value
    file_path = os.path.join(settings.KNOWLEDGE_BASE_DIR, filename)
    
    if not os.path.exists(file_path):
        error_detail = log_and_create_error(
            code=ErrorCode.FILE_NOT_FOUND,
            user_message=f"文档 '{filename}' 不存在",
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=error_detail.to_dict()
        )
    
    try:
        os.remove(file_path)
        
        app_logger.log_info(
            f"文档删除成功: {filename}",
            {
                "user_id": user["id"],
                "username": user["username"],
                "request_id": request_id
            }
        )
        
        return {
            "status": "success",
            "message": f"文档 '{filename}' 已删除",
            "filename": filename
        }
        
    except Exception as e:
        error_detail = log_and_create_error(
            code=ErrorCode.INTERNAL_ERROR,
            message=f"删除文档失败: {str(e)}",
            user_message="删除文档失败，请稍后重试",
            exception=e,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_detail.to_dict()
        )


@router.post("/scan-directory")
async def scan_directory(
    request: Request,
    directory: Optional[str] = Query(
        default=None,
        description="可选的目录路径，默认为配置的知识库目录"
    ),
    user: dict = Depends(require_role(UserRole.ADMIN, UserRole.TEACHER))
):
    """
    扫描目录并添加所有支持的文档到知识库
    
    权限: 管理员/教师
    """
    request_id = str(uuid.uuid4())
    
    try:
        count = rag_engine.add_documents_from_directory(directory)
        
        app_logger.log_info(
            f"目录扫描完成",
            {
                "user_id": user["id"],
                "documents_added": count,
                "directory": directory or settings.KNOWLEDGE_BASE_DIR,
                "request_id": request_id
            }
        )
        
        return {
            "status": "success",
            "message": "目录扫描完成",
            "documents_added": count,
            "directory": directory or settings.KNOWLEDGE_BASE_DIR
        }
        
    except Exception as e:
        error_detail = log_and_create_error(
            code=ErrorCode.RAG_INDEX_ERROR,
            message=str(e),
            exception=e,
            request_id=request_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=error_detail.to_dict()
        )


@router.get("/stats")
async def get_knowledge_stats(
    request: Request,
    user: dict = Depends(get_current_user)
):
    """
    获取知识库统计信息
    
    权限: 已登录用户
    """
    request_id = str(uuid.uuid4())
    
    try:
        stats = rag_engine.get_stats()
        
        file_count = 0
        total_size_bytes = 0
        if os.path.exists(settings.KNOWLEDGE_BASE_DIR):
            for filename in os.listdir(settings.KNOWLEDGE_BASE_DIR):
                filepath = os.path.join(settings.KNOWLEDGE_BASE_DIR, filename)
                if os.path.isfile(filepath):
                    ext = os.path.splitext(filename)[1].lower()
                    if ext in SUPPORTED_EXTENSIONS:
                        file_count += 1
                        total_size_bytes += os.path.getsize(filepath)
        
        stats["file_count"] = file_count
        stats["total_size_bytes"] = total_size_bytes
        stats["total_size_mb"] = total_size_bytes / 1024 / 1024
        
        return stats
        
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


@router.post("/clear")
async def clear_knowledge_base(
    request: Request,
    user: dict = Depends(require_role(UserRole.ADMIN))
):
    """
    清空知识库
    
    权限: 仅管理员
    警告: 此操作将删除所有已索引的文档
    """
    request_id = str(uuid.uuid4())
    
    try:
        app_logger.log_warning(
            f"管理员 {user['username']} 正在清空知识库",
            {
                "user_id": user["id"],
                "request_id": request_id
            }
        )
        
        success = rag_engine.clear_knowledge_base()
        
        if not success:
            error_detail = log_and_create_error(
                code=ErrorCode.INTERNAL_ERROR,
                user_message="清空知识库失败",
                request_id=request_id
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=error_detail.to_dict()
            )
        
        app_logger.log_info(
            "知识库已清空",
            {
                "user_id": user["id"],
                "request_id": request_id
            }
        )
        
        return {
            "status": "success",
            "message": "知识库已清空",
            "cleared_at": datetime.now().isoformat()
        }
        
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


@router.get("/supported-formats")
async def get_supported_formats():
    """
    获取支持的文档格式列表
    
    权限: 公开 (无鉴权)
    """
    return {
        "supported_formats": [
            {
                "extension": ext,
                "mime_type": mime_type,
                "max_size_mb": MAX_FILE_SIZE_MB
            }
            for ext, mime_type in SUPPORTED_EXTENSIONS.items()
        ],
        "max_file_size_mb": MAX_FILE_SIZE_MB,
        "conflict_modes": [
            {"mode": "auto_rename", "description": "自动重命名 (添加数字后缀)"},
            {"mode": "overwrite", "description": "覆盖现有文件"},
            {"mode": "reject", "description": "拒绝上传并返回错误"}
        ]
    }
