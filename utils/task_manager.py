# ============================================
# 异步任务管理器 - 持久化版本
# ============================================
# 解决问题：跨进程任务状态查询、Gateway 重启后状态保留
# 方案：JSON 文件持久化 + 子进程执行

import os
import json
import threading
import time
import uuid
import stat
import subprocess
import sys
from typing import Dict, Any, Optional, List
from datetime import datetime, timedelta
from enum import Enum


class TaskStatus(Enum):
    """
    任务状态（6种状态）
    
    状态流转：
    pending → running → streaming → completed/failed/timeout
    
    - pending: 等待执行（任务已创建）
    - running: 开始执行（Worker 已启动，正在发送请求）
    - streaming: 接收流式数据中（HTTP 连接已建立，正在接收数据）
    - completed: 任务完成
    - failed: 任务失败
    - timeout: 任务超时
    """
    PENDING = "pending"
    RUNNING = "running"
    STREAMING = "streaming"  # 新增：流式数据接收中
    COMPLETED = "completed"
    FAILED = "failed"
    TIMEOUT = "timeout"


# 持久化存储路径
PERSIST_DIR = os.environ.get(
    "OPENCLAW_TASK_DIR",
    "/tmp/openclaw/tasks"
)

# 默认任务保留时间（秒）
DEFAULT_TASK_TTL = int(os.environ.get("OPENCLAW_TASK_TTL", 86400 * 7))  # 7天


def ensure_persist_dir():
    """确保持久化目录存在，并设置安全权限"""
    os.makedirs(PERSIST_DIR, exist_ok=True)
    # 设置目录权限为 700 (仅所有者可访问)
    os.chmod(PERSIST_DIR, stat.S_IRWXU)


def save_task(task_id: str, data: Dict[str, Any]):
    """持久化任务到文件"""
    ensure_persist_dir()
    file_path = os.path.join(PERSIST_DIR, f"{task_id}.json")
    
    try:
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        # 设置文件权限为 600 (仅所有者可读写)
        os.chmod(file_path, stat.S_IRUSR | stat.S_IWUSR)
    except Exception as e:
        print(f"[TaskManager] 保存任务失败: {e}")


def load_task(task_id: str) -> Optional[Dict[str, Any]]:
    """从文件加载任务"""
    file_path = os.path.join(PERSIST_DIR, f"{task_id}.json")
    
    if not os.path.exists(file_path):
        return None
    
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return None


def delete_task(task_id: str):
    """删除任务文件"""
    file_path = os.path.join(PERSIST_DIR, f"{task_id}.json")
    try:
        if os.path.exists(file_path):
            os.remove(file_path)
    except Exception:
        pass


def list_all_tasks() -> List[Dict[str, Any]]:
    """列出所有任务"""
    ensure_persist_dir()
    tasks = []
    
    for filename in os.listdir(PERSIST_DIR):
        if filename.endswith('.json') and filename.startswith('task-'):
            task_id = filename[:-5]
            data = load_task(task_id)
            if data:
                tasks.append(data)
    
    return tasks


def cleanup_expired_tasks(ttl_seconds: int = DEFAULT_TASK_TTL) -> int:
    """
    清理过期任务
    
    Args:
        ttl_seconds: 任务保留时间（秒）
    
    Returns:
        清理的任务数量
    """
    ensure_persist_dir()
    cleaned = 0
    now = datetime.now()
    
    for filename in os.listdir(PERSIST_DIR):
        if filename.endswith('.json') and filename.startswith('task-'):
            file_path = os.path.join(PERSIST_DIR, filename)
            
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                # 检查创建时间
                created_at_str = data.get("created_at")
                if created_at_str:
                    created_at = datetime.fromisoformat(created_at_str)
                    age = (now - created_at).total_seconds()
                    
                    if age > ttl_seconds:
                        os.remove(file_path)
                        cleaned += 1
                        
            except Exception as e:
                # 文件损坏则删除
                try:
                    os.remove(file_path)
                    cleaned += 1
                except:
                    pass
    
    return cleaned


class TaskManager:
    """
    异步任务管理器（持久化版）
    
    特性：
    1. 任务状态持久化到 JSON 文件
    2. 支持跨进程查询任务状态
    3. Gateway 重启后状态不丢失
    4. 自动清理过期任务
    5. 安全的文件权限
    """
    
    _instance = None
    _lock = threading.Lock()
    
    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self):
        if not hasattr(self, '_initialized'):
            self._initialized = True
            # 不再使用 ThreadPoolExecutor，改用 subprocess
            # self._executor = ThreadPoolExecutor(max_workers=10)
            self._task_lock = threading.Lock()
            self._task_ttl = DEFAULT_TASK_TTL
            
            # 启动时清理过期任务
            self.cleanup_expired()
    
    def set_ttl(self, ttl_seconds: int):
        """设置任务保留时间"""
        self._task_ttl = ttl_seconds
    
    def create_task(
        self,
        task_type: str = "chat",
        params: Dict = None,
        # 飞书推送相关参数
        user_open_id: str = None,
        chat_id: str = None,
        message_id: str = None
    ) -> str:
        """
        创建新任务
        
        Args:
            task_type: 任务类型
            params: 任务参数
            user_open_id: 用户 open_id（用于推送通知）
            chat_id: 群聊 ID（用于群聊回复）
            message_id: 原消息 ID（用于回复原消息）
        """
        task_id = f"task-{uuid.uuid4().hex[:12]}"
        
        data = {
            "task_id": task_id,
            "task_type": task_type,
            "params": params or {},
            "status": TaskStatus.PENDING.value,
            "result": None,
            "error": None,
            "created_at": datetime.now().isoformat(),
            "started_at": None,
            "completed_at": None,
            "elapsed_seconds": None,
            # 飞书推送相关
            "feishu": {
                "user_open_id": user_open_id,
                "chat_id": chat_id,
                "message_id": message_id,
                "notify_sent": False,
                "notify_message_id": None,
                "notify_error": None
            }
        }
        
        save_task(task_id, data)
        return task_id
    
    def update_task(self, task_id: str, **kwargs):
        """更新任务状态"""
        data = load_task(task_id)
        if data:
            data.update(kwargs)
            save_task(task_id, data)
    
    def start_task(self, task_id: str):
        """标记任务开始"""
        self.update_task(
            task_id,
            status=TaskStatus.RUNNING.value,
            started_at=datetime.now().isoformat()
        )
    
    def complete_task(self, task_id: str, result: str):
        """标记任务完成"""
        data = load_task(task_id)
        if data:
            started_at = data.get("started_at")
            elapsed = None
            if started_at:
                try:
                    started_dt = datetime.fromisoformat(started_at)
                    elapsed = round((datetime.now() - started_dt).total_seconds(), 1)
                except Exception:
                    pass
            
            self.update_task(
                task_id,
                status=TaskStatus.COMPLETED.value,
                result=result,
                completed_at=datetime.now().isoformat(),
                elapsed_seconds=elapsed
            )
    
    def fail_task(self, task_id: str, error: str):
        """标记任务失败"""
        data = load_task(task_id)
        if data:
            started_at = data.get("started_at")
            elapsed = None
            if started_at:
                try:
                    started_dt = datetime.fromisoformat(started_at)
                    elapsed = round((datetime.now() - started_dt).total_seconds(), 1)
                except Exception:
                    pass
            
            self.update_task(
                task_id,
                status=TaskStatus.FAILED.value,
                error=error,
                completed_at=datetime.now().isoformat(),
                elapsed_seconds=elapsed
            )
    
    def complete_with_notify(
        self,
        task_id: str,
        result: str,
        notify_success: bool = False,
        notify_message_id: str = None,
        notify_error: str = None
    ):
        """
        标记任务完成并记录推送状态
        
        Args:
            task_id: 任务ID
            result: 任务结果
            notify_success: 推送是否成功
            notify_message_id: 推送的消息ID
            notify_error: 推送失败原因
        """
        data = load_task(task_id)
        if data:
            started_at = data.get("started_at")
            elapsed = None
            if started_at:
                try:
                    started_dt = datetime.fromisoformat(started_at)
                    elapsed = round((datetime.now() - started_dt).total_seconds(), 1)
                except Exception:
                    pass
            
            # 更新飞书推送状态
            feishu = data.get("feishu", {})
            feishu["notify_sent"] = notify_success
            feishu["notify_message_id"] = notify_message_id
            feishu["notify_error"] = notify_error
            
            self.update_task(
                task_id,
                status=TaskStatus.COMPLETED.value,
                result=result,
                completed_at=datetime.now().isoformat(),
                elapsed_seconds=elapsed,
                feishu=feishu
            )
    
    def get_pending_notify_tasks(self) -> List[Dict[str, Any]]:
        """
        获取已完成但未推送的任务列表
        
        Returns:
            待推送的任务列表
        """
        tasks = list_all_tasks()
        
        pending = []
        for task in tasks:
            if task.get("status") == TaskStatus.COMPLETED.value:
                feishu = task.get("feishu", {})
                # 有用户ID且未推送
                if feishu.get("user_open_id") and not feishu.get("notify_sent"):
                    pending.append(task)
        
        return pending
    
    def mark_notified(self, task_id: str, message_id: str = None, error: str = None):
        """
        标记任务已推送
        
        Args:
            task_id: 任务ID
            message_id: 推送的消息ID
            error: 推送失败原因
        """
        data = load_task(task_id)
        if data:
            feishu = data.get("feishu", {})
            feishu["notify_sent"] = error is None
            feishu["notify_message_id"] = message_id
            feishu["notify_error"] = error
            self.update_task(task_id, feishu=feishu)
    
    def get_status(self, task_id: str) -> Dict[str, Any]:
        """查询任务状态"""
        data = load_task(task_id)
        
        if not data:
            return {
                "task_id": task_id,
                "status": "not_found",
                "error": "任务不存在"
            }
        
        return data
    
    def list_tasks(self, status: str = None, limit: int = 100) -> List[Dict[str, Any]]:
        """
        列出任务
        
        Args:
            status: 按状态过滤 (pending/running/completed/failed)
            limit: 返回数量限制
        """
        tasks = list_all_tasks()
        
        if status:
            tasks = [t for t in tasks if t.get("status") == status]
        
        # 按创建时间倒序
        tasks.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        
        return tasks[:limit]
    
    def cleanup_expired(self, ttl_seconds: int = None) -> int:
        """
        清理过期任务
        
        Args:
            ttl_seconds: 任务保留时间，默认使用实例配置
        
        Returns:
            清理的任务数量
        """
        ttl = ttl_seconds or self._task_ttl
        return cleanup_expired_tasks(ttl)
    
    def delete_task(self, task_id: str) -> bool:
        """删除指定任务"""
        data = load_task(task_id)
        if data:
            delete_task(task_id)
            return True
        return False
    
    def submit(self, func=None, task_id: str = None, *args, **kwargs):
        """
        提交异步任务
        
        任务提交后由守护进程 (task_daemon.py) 监控并执行。
        守护进程会：
        1. 监控任务目录 /tmp/openclaw/tasks/
        2. 发现 pending 状态的任务
        3. 启动 task_worker.py 执行任务
        4. 管理并发控制（MAX_WORKERS=10）
        
        如果守护进程未运行，任务会保持 pending 状态直到守护进程启动。
        """
        # 只创建任务文件，不直接启动 worker
        # 守护进程会监控任务目录并启动 worker
        print(f"[TaskManager] 任务已提交: {task_id}，等待守护进程执行")


# 全局单例
task_manager = TaskManager()
