"""
知识库API路由
Knowledge Base API Routes
"""

import os
from typing import Optional, List
from fastapi import APIRouter, HTTPException, UploadFile, File, Form, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from backend.app.config import settings
from backend.app.models import RAGSearchResult
from backend.app.services import rag_engine

router = APIRouter(prefix="/api/knowledge", tags=["Knowledge Base"])


class SearchRequest(BaseModel):
    """搜索请求"""
    query: str
    k: int = 5
    filter_metadata: Optional[dict] = None


class AddTextRequest(BaseModel):
    """添加文本请求"""
    text: str
    metadata: Optional[dict] = None


@router.post("/search")
async def search_knowledge(request: SearchRequest):
    """
    搜索知识库
    
    使用RAG检索相关文档
    """
    try:
        result = rag_engine.search(
            query=request.query,
            k=request.k,
            filter_metadata=request.filter_metadata
        )
        
        return result
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/add-document")
async def add_document(
    file: UploadFile = File(...),
    metadata: Optional[str] = Form(None)
):
    """
    上传文档到知识库
    
    支持的格式: .txt, .pdf, .docx, .doc, .md
    """
    try:
        import json
        
        filename = file.filename
        ext = os.path.splitext(filename)[1].lower()
        
        supported_types = ['.txt', '.pdf', '.docx', '.doc', '.md']
        if ext not in supported_types:
            raise HTTPException(
                status_code=400,
                detail=f"不支持的文件格式。支持的格式: {supported_types}"
            )
        
        os.makedirs(settings.KNOWLEDGE_BASE_DIR, exist_ok=True)
        file_path = os.path.join(settings.KNOWLEDGE_BASE_DIR, filename)
        
        contents = await file.read()
        with open(file_path, "wb") as f:
            f.write(contents)
        
        metadata_dict = {}
        if metadata:
            try:
                metadata_dict = json.loads(metadata)
            except:
                pass
        
        success = rag_engine.add_document(file_path)
        
        if not success:
            raise HTTPException(status_code=500, detail="文档添加失败")
        
        return {
            "status": "success",
            "filename": filename,
            "path": file_path,
            "metadata": metadata_dict
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/add-text")
async def add_text(request: AddTextRequest):
    """
    添加纯文本到知识库
    """
    try:
        success = rag_engine.add_text(
            text=request.text,
            metadata=request.metadata
        )
        
        if not success:
            raise HTTPException(status_code=500, detail="文本添加失败")
        
        return {
            "status": "success",
            "text_length": len(request.text)
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/scan-directory")
async def scan_directory(directory: Optional[str] = None):
    """
    扫描目录并添加所有支持的文档到知识库
    
    Args:
        directory: 可选的目录路径，默认为配置的知识库目录
    """
    try:
        count = rag_engine.add_documents_from_directory(directory)
        
        return {
            "status": "success",
            "documents_added": count,
            "directory": directory or settings.KNOWLEDGE_BASE_DIR
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/stats")
async def get_knowledge_stats():
    """
    获取知识库统计信息
    """
    try:
        stats = rag_engine.get_stats()
        
        return stats
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/clear")
async def clear_knowledge_base():
    """
    清空知识库
    
    警告: 此操作将删除所有已索引的文档
    """
    try:
        success = rag_engine.clear_knowledge_base()
        
        if not success:
            raise HTTPException(status_code=500, detail="清空知识库失败")
        
        return {
            "status": "success",
            "message": "知识库已清空"
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/supported-formats")
async def get_supported_formats():
    """
    获取支持的文档格式列表
    """
    return {
        "supported_formats": [
            ".txt - 文本文件",
            ".pdf - PDF文档",
            ".docx/.doc - Word文档",
            ".md - Markdown文档"
        ]
    }
