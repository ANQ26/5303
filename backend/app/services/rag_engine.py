"""
RAG检索增强引擎
Retrieval-Augmented Generation Engine
"""

import os
import uuid
from datetime import datetime
from typing import Optional, List, Dict, Any
from collections import deque

from backend.app.config import settings
from backend.app.models import (
    RAGSearchResult,
    ChatMessage
)

try:
    from langchain_community.document_loaders import (
        TextLoader,
        PyPDFLoader,
        Docx2txtLoader,
        UnstructuredMarkdownLoader
    )
    from langchain.text_splitter import RecursiveCharacterTextSplitter
    from langchain_community.vectorstores import Chroma
    from langchain_openai import OpenAIEmbeddings, ChatOpenAI
    HAS_LANGCHAIN = True
except ImportError:
    HAS_LANGCHAIN = False

try:
    import chromadb
    HAS_CHROMADB = True
except ImportError:
    HAS_CHROMADB = False


class RAGEngine:
    """
    检索增强生成引擎
    用于动态检索知识库，支持多种文档格式
    """
    
    def __init__(self):
        self._initialized = False
        self._vector_store = None
        self._embeddings = None
        self._text_splitter = None
        
        self._document_types = {
            ".txt": TextLoader,
            ".pdf": PyPDFLoader,
            ".docx": Docx2txtLoader,
            ".doc": Docx2txtLoader,
            ".md": UnstructuredMarkdownLoader
        }
        
        self._search_history = deque(maxlen=100)
    
    def initialize(self) -> bool:
        """初始化RAG引擎"""
        if self._initialized:
            return True
        
        if not HAS_LANGCHAIN:
            print("警告: langchain未安装，RAG功能不可用")
            return False
        
        try:
            os.makedirs(settings.CHROMA_PERSIST_DIR, exist_ok=True)
            os.makedirs(settings.KNOWLEDGE_BASE_DIR, exist_ok=True)
            
            if settings.OPENAI_API_KEY:
                self._embeddings = OpenAIEmbeddings(
                    model="text-embedding-ada-002",
                    openai_api_key=settings.OPENAI_API_KEY,
                    openai_api_base=settings.OPENAI_BASE_URL
                )
            else:
                print("警告: 未配置OpenAI API Key，使用默认嵌入")
                from langchain_community.embeddings import HuggingFaceEmbeddings
                self._embeddings = HuggingFaceEmbeddings(
                    model_name="all-MiniLM-L6-v2"
                )
            
            self._text_splitter = RecursiveCharacterTextSplitter(
                chunk_size=1000,
                chunk_overlap=200,
                length_function=len,
                separators=["\n\n", "\n", "。", "？", "！", ".", "?", "!", " ", ""]
            )
            
            if HAS_CHROMADB:
                try:
                    self._vector_store = Chroma(
                        persist_directory=settings.CHROMA_PERSIST_DIR,
                        embedding_function=self._embeddings
                    )
                except Exception as e:
                    print(f"Chroma初始化错误: {e}")
                    self._vector_store = None
            else:
                print("警告: chromadb未安装，向量存储不可用")
                self._vector_store = None
            
            self._initialized = True
            return True
            
        except Exception as e:
            print(f"RAG引擎初始化失败: {e}")
            return False
    
    def _get_loader(self, file_path: str):
        """根据文件扩展名获取加载器"""
        ext = os.path.splitext(file_path)[1].lower()
        loader_class = self._document_types.get(ext)
        
        if loader_class:
            return loader_class(file_path)
        else:
            return TextLoader(file_path, encoding="utf-8")
    
    def add_document(self, file_path: str) -> bool:
        """
        添加单个文档到知识库
        
        Args:
            file_path: 文档路径
            
        Returns:
            bool: 是否成功
        """
        if not self._initialized and not self.initialize():
            return False
        
        if not os.path.exists(file_path):
            return False
        
        try:
            loader = self._get_loader(file_path)
            documents = loader.load()
            
            splits = self._text_splitter.split_documents(documents)
            
            if self._vector_store and splits:
                self._vector_store.add_documents(splits)
                if hasattr(self._vector_store, 'persist'):
                    self._vector_store.persist()
            
            return True
            
        except Exception as e:
            print(f"添加文档失败: {e}")
            return False
    
    def add_documents_from_directory(self, directory: Optional[str] = None) -> int:
        """
        从目录添加所有支持的文档
        
        Args:
            directory: 目录路径，默认为配置的知识库目录
            
        Returns:
            int: 成功添加的文档数量
        """
        if directory is None:
            directory = settings.KNOWLEDGE_BASE_DIR
        
        if not os.path.exists(directory):
            return 0
        
        count = 0
        for root, _, files in os.walk(directory):
            for file in files:
                ext = os.path.splitext(file)[1].lower()
                if ext in self._document_types:
                    file_path = os.path.join(root, file)
                    if self.add_document(file_path):
                        count += 1
        
        return count
    
    def search(
        self,
        query: str,
        k: int = 5,
        filter_metadata: Optional[Dict] = None
    ) -> RAGSearchResult:
        """
        检索相关文档
        
        Args:
            query: 查询文本
            k: 返回结果数量
            filter_metadata: 元数据过滤条件
            
        Returns:
            RAGSearchResult: 检索结果
        """
        start_time = datetime.now()
        
        result = RAGSearchResult(
            query=query,
            total_results=0,
            search_time_ms=0.0
        )
        
        if not self._initialized and not self.initialize():
            return result
        
        if not self._vector_store:
            return result
        
        try:
            search_kwargs = {"k": k}
            if filter_metadata:
                search_kwargs["filter"] = filter_metadata
            
            docs_with_scores = self._vector_store.similarity_search_with_score(
                query,
                k=k
            )
            
            results = []
            scores = []
            
            for doc, score in docs_with_scores:
                results.append({
                    "content": doc.page_content,
                    "metadata": doc.metadata,
                    "relevance_score": float(1.0 - score) if score <= 1.0 else float(score)
                })
                scores.append(float(1.0 - score) if score <= 1.0 else float(score))
            
            result.results = results
            result.total_results = len(results)
            result.relevance_scores = scores
            
            end_time = datetime.now()
            result.search_time_ms = (end_time - start_time).total_seconds() * 1000
            
            self._search_history.append({
                "query": query,
                "results_count": len(results),
                "timestamp": datetime.now()
            })
            
            return result
            
        except Exception as e:
            print(f"RAG检索错误: {e}")
            return result
    
    def get_context_for_chat(
        self,
        message: str,
        context_history: List[ChatMessage],
        k: int = 3
    ) -> List[str]:
        """
        为聊天消息获取相关上下文
        
        Args:
            message: 当前用户消息
            context_history: 历史对话消息
            k: 返回上下文数量
            
        Returns:
            List[str]: 相关上下文文本列表
        """
        context_texts = []
        
        search_queries = [message]
        
        if context_history:
            recent_messages = context_history[-3:]
            history_context = " ".join([msg.content for msg in recent_messages])
            search_queries.append(history_context)
        
        for query in search_queries:
            result = self.search(query, k=k)
            for r in result.results:
                content = r.get("content", "")
                if content and content not in context_texts:
                    context_texts.append(content)
        
        return context_texts[:k * 2]
    
    def add_text(
        self,
        text: str,
        metadata: Optional[Dict[str, Any]] = None
    ) -> bool:
        """
        添加纯文本到知识库
        
        Args:
            text: 文本内容
            metadata: 元数据
            
        Returns:
            bool: 是否成功
        """
        if not self._initialized and not self.initialize():
            return False
        
        if not self._vector_store:
            return False
        
        try:
            from langchain.schema import Document
            
            doc = Document(
                page_content=text,
                metadata=metadata or {}
            )
            
            splits = self._text_splitter.split_documents([doc])
            
            if splits:
                self._vector_store.add_documents(splits)
                if hasattr(self._vector_store, 'persist'):
                    self._vector_store.persist()
            
            return True
            
        except Exception as e:
            print(f"添加文本失败: {e}")
            return False
    
    def clear_knowledge_base(self) -> bool:
        """
        清空知识库
        
        Returns:
            bool: 是否成功
        """
        if not self._vector_store:
            return True
        
        try:
            if hasattr(self._vector_store, '_collection'):
                self._vector_store._collection.delete()
            
            if os.path.exists(settings.CHROMA_PERSIST_DIR):
                import shutil
                shutil.rmtree(settings.CHROMA_PERSIST_DIR)
                os.makedirs(settings.CHROMA_PERSIST_DIR, exist_ok=True)
            
            self._vector_store = None
            self._initialized = False
            
            return self.initialize()
            
        except Exception as e:
            print(f"清空知识库失败: {e}")
            return False
    
    def get_stats(self) -> Dict[str, Any]:
        """
        获取知识库统计信息
        
        Returns:
            Dict: 统计信息
        """
        stats = {
            "initialized": self._initialized,
            "vector_store_available": self._vector_store is not None,
            "search_history_count": len(self._search_history),
            "knowledge_base_dir": settings.KNOWLEDGE_BASE_DIR,
            "chroma_dir": settings.CHROMA_PERSIST_DIR
        }
        
        if self._vector_store and hasattr(self._vector_store, '_collection'):
            try:
                collection = self._vector_store._collection
                stats["document_count"] = collection.count()
            except:
                stats["document_count"] = "unknown"
        
        return stats


rag_engine = RAGEngine()
