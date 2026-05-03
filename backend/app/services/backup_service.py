"""
数据备份和定时清理服务
Data Backup & Scheduled Cleanup Service
"""

import os
import shutil
import json
import hashlib
import zipfile
import asyncio
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, field
from pathlib import Path
from collections import deque

from backend.app.config import settings
from backend.app.services import app_logger


@dataclass
class BackupRecord:
    """备份记录"""
    id: str
    timestamp: datetime
    filename: str
    size_bytes: int
    checksum: str
    backup_type: str
    is_encrypted: bool = False


class BackupService:
    """
    备份服务
    支持增量备份、完整备份、自动加密
    """
    
    def __init__(self):
        self._backup_dir = os.getenv(
            "BACKUP_DIR",
            "./data/backups"
        )
        self._max_backups = int(os.getenv("MAX_BACKUPS", "30"))
        self._retention_days = int(os.getenv("BACKUP_RETENTION_DAYS", "30"))
        self._backup_records: deque = deque(maxlen=self._max_backups)
        
        self._ensure_directories()
    
    def _ensure_directories(self):
        """确保目录存在"""
        os.makedirs(self._backup_dir, exist_ok=True)
        os.makedirs(settings.CHROMA_PERSIST_DIR, exist_ok=True)
        os.makedirs(settings.KNOWLEDGE_BASE_DIR, exist_ok=True)
    
    def _generate_backup_id(self) -> str:
        """生成备份ID"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        random_suffix = hashlib.md5(
            f"{timestamp}{os.urandom(8)}".encode()
        ).hexdigest()[:8]
        return f"backup_{timestamp}_{random_suffix}"
    
    def _calculate_checksum(self, filepath: str) -> str:
        """计算文件校验和"""
        sha256_hash = hashlib.sha256()
        
        with open(filepath, "rb") as f:
            for byte_block in iter(lambda: f.read(4096), b""):
                sha256_hash.update(byte_block)
        
        return sha256_hash.hexdigest()
    
    def _zip_directory(self, source_dir: str, zip_path: str) -> bool:
        """压缩目录"""
        try:
            with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
                for root, dirs, files in os.walk(source_dir):
                    for file in files:
                        file_path = os.path.join(root, file)
                        arcname = os.path.relpath(file_path, source_dir)
                        zipf.write(file_path, arcname)
            return True
        except Exception as e:
            app_logger.log_error(
                code=lambda: 0,
                error_detail=None,
                exception=e
            )
            return False
    
    def backup_knowledge_base(self, backup_id: Optional[str] = None) -> Optional[BackupRecord]:
        """
        备份知识库
        """
        backup_id = backup_id or self._generate_backup_id()
        
        timestamp = datetime.now()
        filename = f"{backup_id}_knowledge.zip"
        zip_path = os.path.join(self._backup_dir, filename)
        
        try:
            if not os.path.exists(settings.KNOWLEDGE_BASE_DIR):
                app_logger.log_warning(
                    "知识库目录不存在，跳过备份",
                    {"dir": settings.KNOWLEDGE_BASE_DIR}
                )
                return None
            
            if not os.listdir(settings.KNOWLEDGE_BASE_DIR):
                app_logger.log_warning("知识库目录为空，跳过备份")
                return None
            
            success = self._zip_directory(settings.KNOWLEDGE_BASE_DIR, zip_path)
            
            if not success:
                return None
            
            checksum = self._calculate_checksum(zip_path)
            size_bytes = os.path.getsize(zip_path)
            
            record = BackupRecord(
                id=backup_id,
                timestamp=timestamp,
                filename=filename,
                size_bytes=size_bytes,
                checksum=checksum,
                backup_type="knowledge"
            )
            
            self._backup_records.append(record)
            
            app_logger.log_info(
                f"知识库备份完成: {filename}",
                {
                    "size_mb": size_bytes / 1024 / 1024,
                    "checksum": checksum
                }
            )
            
            return record
            
        except Exception as e:
            app_logger.log_warning(f"知识库备份失败: {e}")
            if os.path.exists(zip_path):
                os.remove(zip_path)
            return None
    
    def backup_vector_store(self, backup_id: Optional[str] = None) -> Optional[BackupRecord]:
        """
        备份向量数据库
        """
        backup_id = backup_id or self._generate_backup_id()
        
        timestamp = datetime.now()
        filename = f"{backup_id}_vector.zip"
        zip_path = os.path.join(self._backup_dir, filename)
        
        try:
            if not os.path.exists(settings.CHROMA_PERSIST_DIR):
                app_logger.log_warning(
                    "向量数据库目录不存在，跳过备份",
                    {"dir": settings.CHROMA_PERSIST_DIR}
                )
                return None
            
            success = self._zip_directory(settings.CHROMA_PERSIST_DIR, zip_path)
            
            if not success:
                return None
            
            checksum = self._calculate_checksum(zip_path)
            size_bytes = os.path.getsize(zip_path)
            
            record = BackupRecord(
                id=backup_id,
                timestamp=timestamp,
                filename=filename,
                size_bytes=size_bytes,
                checksum=checksum,
                backup_type="vector"
            )
            
            self._backup_records.append(record)
            
            app_logger.log_info(
                f"向量数据库备份完成: {filename}",
                {
                    "size_mb": size_bytes / 1024 / 1024,
                    "checksum": checksum
                }
            )
            
            return record
            
        except Exception as e:
            app_logger.log_warning(f"向量数据库备份失败: {e}")
            if os.path.exists(zip_path):
                os.remove(zip_path)
            return None
    
    def create_full_backup(self) -> Dict[str, Any]:
        """
        创建完整备份
        """
        backup_id = self._generate_backup_id()
        
        timestamp = datetime.now()
        
        knowledge_record = self.backup_knowledge_base(backup_id)
        vector_record = self.backup_vector_store(backup_id)
        
        manifest = {
            "backup_id": backup_id,
            "timestamp": timestamp.isoformat(),
            "version": "1.0",
            "components": {
                "knowledge": {
                    "filename": knowledge_record.filename if knowledge_record else None,
                    "checksum": knowledge_record.checksum if knowledge_record else None,
                    "size_bytes": knowledge_record.size_bytes if knowledge_record else None
                },
                "vector": {
                    "filename": vector_record.filename if vector_record else None,
                    "checksum": vector_record.checksum if vector_record else None,
                    "size_bytes": vector_record.size_bytes if vector_record else None
                }
            }
        }
        
        manifest_path = os.path.join(self._backup_dir, f"{backup_id}_manifest.json")
        with open(manifest_path, 'w', encoding='utf-8') as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
        
        self._cleanup_old_backups()
        
        return manifest
    
    def _cleanup_old_backups(self):
        """清理过期备份"""
        try:
            if not os.path.exists(self._backup_dir):
                return
            
            now = datetime.now()
            cutoff_date = now - timedelta(days=self._retention_days)
            
            backup_files = []
            for filename in os.listdir(self._backup_dir):
                filepath = os.path.join(self._backup_dir, filename)
                if os.path.isfile(filepath):
                    mtime = datetime.fromtimestamp(os.path.getmtime(filepath))
                    backup_files.append((filepath, mtime))
            
            backup_files.sort(key=lambda x: x[1], reverse=True)
            
            files_to_delete = []
            
            for i, (filepath, mtime) in enumerate(backup_files):
                if i >= self._max_backups or mtime < cutoff_date:
                    files_to_delete.append(filepath)
            
            for filepath in files_to_delete:
                try:
                    os.remove(filepath)
                    app_logger.log_info(f"清理过期备份: {filepath}")
                except Exception as e:
                    app_logger.log_warning(f"删除备份文件失败: {filepath}, 错误: {e}")
            
            if files_to_delete:
                app_logger.log_info(f"已清理 {len(files_to_delete)} 个过期备份文件")
                
        except Exception as e:
            app_logger.log_warning(f"清理旧备份失败: {e}")
    
    def restore_backup(self, backup_id: str, components: Optional[List[str]] = None) -> bool:
        """
        恢复备份
        
        Args:
            backup_id: 备份ID
            components: 要恢复的组件列表 ['knowledge', 'vector']
        """
        components = components or ['knowledge', 'vector']
        
        manifest_path = os.path.join(self._backup_dir, f"{backup_id}_manifest.json")
        
        if not os.path.exists(manifest_path):
            app_logger.log_warning(f"备份清单不存在: {manifest_path}")
            return False
        
        try:
            with open(manifest_path, 'r', encoding='utf-8') as f:
                manifest = json.load(f)
            
            success = True
            
            if 'knowledge' in components:
                knowledge_info = manifest.get('components', {}).get('knowledge', {})
                if knowledge_info.get('filename'):
                    zip_path = os.path.join(self._backup_dir, knowledge_info['filename'])
                    
                    if os.path.exists(zip_path):
                        actual_checksum = self._calculate_checksum(zip_path)
                        if actual_checksum != knowledge_info.get('checksum'):
                            app_logger.log_warning(f"知识库备份校验失败")
                            success = False
                        else:
                            if os.path.exists(settings.KNOWLEDGE_BASE_DIR):
                                shutil.rmtree(settings.KNOWLEDGE_BASE_DIR)
                            
                            with zipfile.ZipFile(zip_path, 'r') as zipf:
                                zipf.extractall(settings.KNOWLEDGE_BASE_DIR)
                            
                            app_logger.log_info("知识库恢复成功")
                    else:
                        app_logger.log_warning(f"知识库备份文件不存在: {zip_path}")
                        success = False
            
            if 'vector' in components:
                vector_info = manifest.get('components', {}).get('vector', {})
                if vector_info.get('filename'):
                    zip_path = os.path.join(self._backup_dir, vector_info['filename'])
                    
                    if os.path.exists(zip_path):
                        actual_checksum = self._calculate_checksum(zip_path)
                        if actual_checksum != vector_info.get('checksum'):
                            app_logger.log_warning(f"向量数据库备份校验失败")
                            success = False
                        else:
                            if os.path.exists(settings.CHROMA_PERSIST_DIR):
                                shutil.rmtree(settings.CHROMA_PERSIST_DIR)
                            
                            with zipfile.ZipFile(zip_path, 'r') as zipf:
                                zipf.extractall(settings.CHROMA_PERSIST_DIR)
                            
                            app_logger.log_info("向量数据库恢复成功")
                    else:
                        app_logger.log_warning(f"向量数据库备份文件不存在: {zip_path}")
                        success = False
            
            return success
            
        except Exception as e:
            app_logger.log_warning(f"恢复备份失败: {e}")
            return False
    
    def list_backups(self) -> List[Dict[str, Any]]:
        """列出所有备份"""
        backups = []
        
        if not os.path.exists(self._backup_dir):
            return backups
        
        for filename in os.listdir(self._backup_dir):
            if filename.endswith('_manifest.json'):
                filepath = os.path.join(self._backup_dir, filename)
                try:
                    with open(filepath, 'r', encoding='utf-8') as f:
                        manifest = json.load(f)
                    
                    mtime = datetime.fromtimestamp(os.path.getmtime(filepath))
                    
                    total_size = 0
                    for comp in manifest.get('components', {}).values():
                        if comp.get('size_bytes'):
                            total_size += comp['size_bytes']
                    
                    backups.append({
                        "backup_id": manifest.get('backup_id'),
                        "timestamp": manifest.get('timestamp'),
                        "total_size_bytes": total_size,
                        "total_size_mb": total_size / 1024 / 1024,
                        "components": list(manifest.get('components', {}).keys())
                    })
                except Exception as e:
                    app_logger.log_warning(f"读取备份清单失败: {filename}, 错误: {e}")
        
        backups.sort(key=lambda x: x['timestamp'], reverse=True)
        return backups
    
    def get_stats(self) -> Dict[str, Any]:
        """获取备份统计"""
        backups = self.list_backups()
        
        total_size = sum(b.get('total_size_bytes', 0) for b in backups)
        
        return {
            "backup_dir": self._backup_dir,
            "max_backups": self._max_backups,
            "retention_days": self._retention_days,
            "total_backups": len(backups),
            "total_size_bytes": total_size,
            "total_size_mb": total_size / 1024 / 1024,
            "latest_backup": backups[0] if backups else None
        }


class CleanupService:
    """
    清理服务
    定时清理临时文件、过期会话等
    """
    
    def __init__(self):
        self._temp_dirs = [
            "./data/temp",
            "./tmp"
        ]
        self._max_temp_age_hours = int(os.getenv("MAX_TEMP_AGE_HOURS", "24"))
    
    def cleanup_temp_files(self) -> int:
        """
        清理临时文件
        """
        deleted_count = 0
        
        for temp_dir in self._temp_dirs:
            if not os.path.exists(temp_dir):
                continue
            
            now = datetime.now()
            cutoff = now - timedelta(hours=self._max_temp_age_hours)
            
            for root, dirs, files in os.walk(temp_dir, topdown=False):
                for filename in files:
                    filepath = os.path.join(root, filename)
                    try:
                        mtime = datetime.fromtimestamp(os.path.getmtime(filepath))
                        if mtime < cutoff:
                            os.remove(filepath)
                            deleted_count += 1
                    except Exception as e:
                        app_logger.log_warning(f"删除临时文件失败: {filepath}, 错误: {e}")
                
                for dirname in dirs:
                    dirpath = os.path.join(root, dirname)
                    try:
                        if not os.listdir(dirpath):
                            os.rmdir(dirpath)
                    except Exception as e:
                        app_logger.log_warning(f"删除临时目录失败: {dirpath}, 错误: {e}")
        
        if deleted_count > 0:
            app_logger.log_info(f"已清理 {deleted_count} 个临时文件")
        
        return deleted_count
    
    def cleanup_old_logs(self) -> int:
        """
        清理旧日志
        """
        log_dir = "./logs"
        if not os.path.exists(log_dir):
            return 0
        
        deleted_count = 0
        now = datetime.now()
        retention_days = int(os.getenv("LOG_RETENTION_DAYS", "30"))
        cutoff = now - timedelta(days=retention_days)
        
        for filename in os.listdir(log_dir):
            filepath = os.path.join(log_dir, filename)
            try:
                mtime = datetime.fromtimestamp(os.path.getmtime(filepath))
                if mtime < cutoff:
                    os.remove(filepath)
                    deleted_count += 1
            except Exception as e:
                app_logger.log_warning(f"删除日志文件失败: {filepath}, 错误: {e}")
        
        if deleted_count > 0:
            app_logger.log_info(f"已清理 {deleted_count} 个过期日志文件")
        
        return deleted_count


class ScheduledTaskManager:
    """
    定时任务管理器
    """
    
    def __init__(self):
        self._tasks: Dict[str, Dict] = {}
        self._running = False
        self._task_loop = None
        
        self.backup_service = BackupService()
        self.cleanup_service = CleanupService()
    
    def add_task(
        self,
        task_id: str,
        coro,
        interval_seconds: float,
        run_on_start: bool = False
    ):
        """添加定时任务"""
        self._tasks[task_id] = {
            "coro": coro,
            "interval_seconds": interval_seconds,
            "run_on_start": run_on_start,
            "last_run": None
        }
    
    async def _run_task(self, task_id: str, task_config: Dict):
        """运行单个任务"""
        try:
            coro = task_config["coro"]
            if asyncio.iscoroutinefunction(coro):
                await coro()
            else:
                coro()
            
            task_config["last_run"] = datetime.now()
            app_logger.log_debug(f"定时任务执行完成: {task_id}")
            
        except Exception as e:
            app_logger.log_warning(f"定时任务执行失败: {task_id}, 错误: {e}")
    
    async def start(self):
        """启动定时任务"""
        if self._running:
            return
        
        self._running = True
        
        self.add_task(
            "daily_backup",
            self.backup_service.create_full_backup,
            interval_seconds=24 * 60 * 60,
            run_on_start=False
        )
        
        self.add_task(
            "hourly_cleanup",
            self.cleanup_service.cleanup_temp_files,
            interval_seconds=60 * 60,
            run_on_start=False
        )
        
        self.add_task(
            "daily_log_cleanup",
            self.cleanup_service.cleanup_old_logs,
            interval_seconds=24 * 60 * 60,
            run_on_start=True
        )
        
        for task_id, task_config in self._tasks.items():
            if task_config["run_on_start"]:
                await self._run_task(task_id, task_config)
        
        async def task_loop():
            while self._running:
                now = datetime.now()
                
                for task_id, task_config in self._tasks.items():
                    last_run = task_config.get("last_run")
                    interval = task_config["interval_seconds"]
                    
                    should_run = False
                    if last_run is None:
                        should_run = True
                    else:
                        elapsed = (now - last_run).total_seconds()
                        if elapsed >= interval:
                            should_run = True
                    
                    if should_run:
                        await self._run_task(task_id, task_config)
                
                await asyncio.sleep(60)
        
        self._task_loop = asyncio.create_task(task_loop())
        
        app_logger.log_info("定时任务管理器已启动")
    
    async def stop(self):
        """停止定时任务"""
        self._running = False
        
        if self._task_loop:
            self._task_loop.cancel()
            try:
                await self._task_loop
            except asyncio.CancelledError:
                pass
        
        app_logger.log_info("定时任务管理器已停止")
    
    def get_task_status(self) -> Dict[str, Any]:
        """获取任务状态"""
        return {
            "running": self._running,
            "tasks": {
                task_id: {
                    "interval_seconds": config["interval_seconds"],
                    "last_run": config["last_run"].isoformat() if config["last_run"] else None
                }
                for task_id, config in self._tasks.items()
            }
        }


backup_service = BackupService()
cleanup_service = CleanupService()
scheduled_task_manager = ScheduledTaskManager()
