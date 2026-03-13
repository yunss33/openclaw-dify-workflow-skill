# ============================================
# AI智能体连接器 V2 - 进度跟踪工具
# ============================================
# 功能：
# 1. 任务进度跟踪
# 2. 临时文件管理
# 3. 实时进度查询

import os
import json
import time
from typing import Dict, Any, Optional
from datetime import datetime
from threading import Lock


class ProgressTracker:
    """进度跟踪器"""

    def __init__(self, temp_dir: str = "/tmp/ai_agent_progress"):
        """
        Args:
            temp_dir: 临时文件目录
        """
        self.temp_dir = temp_dir
        self.lock = Lock()

        # 确保目录存在
        os.makedirs(temp_dir, exist_ok=True)

    def start_task(
        self,
        task_id: str,
        agent_id: str = None,
        message: str = None
    ) -> str:
        """
        开始任务（创建临时文件）

        Args:
            task_id: 任务ID
            agent_id: 智能体ID
            message: 用户消息

        Returns:
            临时文件路径
        """
        from .status import AgentStatus

        progress_data = {
            "status": AgentStatus.PENDING.value,
            "task_id": task_id,
            "agent_id": agent_id,
            "message": message,
            "start_time": datetime.now().isoformat(),
            "progress": 0,
            "steps": []
        }

        temp_file = self._get_temp_file(task_id)
        self._write_temp_file(temp_file, progress_data)

        return temp_file

    def update_progress(
        self,
        task_id: str,
        progress: int,
        step: str = None
    ):
        """
        更新进度

        Args:
            task_id: 任务ID
            progress: 进度（0-100）
            step: 当前步骤描述
        """
        temp_file = self._get_temp_file(task_id)

        if not os.path.exists(temp_file):
            return

        with self.lock:
            progress_data = self._read_temp_file(temp_file)

            progress_data["progress"] = min(100, max(0, progress))

            if step:
                progress_data["steps"].append({
                    "time": datetime.now().isoformat(),
                    "step": step
                })

            self._write_temp_file(temp_file, progress_data)

    def complete_task(
        self,
        task_id: str,
        result_file: str,
        duration_ms: int
    ):
        """
        完成任务（删除临时文件）

        Args:
            task_id: 任务ID
            result_file: 结果文件路径
            duration_ms: 耗时（毫秒）
        """
        temp_file = self._get_temp_file(task_id)

        if os.path.exists(temp_file):
            # 更新最终状态
            with self.lock:
                progress_data = self._read_temp_file(temp_file)
                progress_data["status"] = "success"
                progress_data["progress"] = 100
                progress_data["end_time"] = datetime.now().isoformat()
                progress_data["duration_ms"] = duration_ms
                progress_data["result_file"] = result_file
                self._write_temp_file(temp_file, progress_data)

            # 删除临时文件
            try:
                os.remove(temp_file)
            except Exception:
                pass

    def fail_task(
        self,
        task_id: str,
        error: str,
        error_file: str = None
    ):
        """
        任务失败

        Args:
            task_id: 任务ID
            error: 错误信息
            error_file: 错误文件路径
        """
        temp_file = self._get_temp_file(task_id)

        if os.path.exists(temp_file):
            # 更新最终状态
            with self.lock:
                progress_data = self._read_temp_file(temp_file)
                progress_data["status"] = "failed"
                progress_data["progress"] = 0
                progress_data["end_time"] = datetime.now().isoformat()
                progress_data["error"] = error
                if error_file:
                    progress_data["error_file"] = error_file
                self._write_temp_file(temp_file, progress_data)

            # 删除临时文件
            try:
                os.remove(temp_file)
            except Exception:
                pass

    def get_progress(self, task_id: str) -> Optional[Dict[str, Any]]:
        """
        获取任务进度

        Args:
            task_id: 任务ID

        Returns:
            进度信息（如果任务已完成，返回 None）
        """
        temp_file = self._get_temp_file(task_id)

        if not os.path.exists(temp_file):
            return None

        return self._read_temp_file(temp_file)

    def _get_temp_file(self, task_id: str) -> str:
        """
        获取临时文件路径

        Args:
            task_id: 任务ID

        Returns:
            临时文件路径
        """
        return os.path.join(self.temp_dir, f"{task_id}.json")

    def _read_temp_file(self, file_path: str) -> Dict[str, Any]:
        """
        读取临时文件

        Args:
            file_path: 文件路径

        Returns:
            文件内容
        """
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return {}

    def _write_temp_file(self, file_path: str, data: Dict[str, Any]):
        """
        写入临时文件

        Args:
            file_path: 文件路径
            data: 数据
        """
        try:
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def cleanup(self, max_age_seconds: int = 3600):
        """
        清理过期临时文件

        Args:
            max_age_seconds: 最大存活时间（秒）
        """
        now = time.time()

        for filename in os.listdir(self.temp_dir):
            file_path = os.path.join(self.temp_dir, filename)

            try:
                file_mtime = os.path.getmtime(file_path)
                age_seconds = now - file_mtime

                if age_seconds > max_age_seconds:
                    os.remove(file_path)
            except Exception:
                pass


class ProgressContext:
    """进度上下文管理器（用于 with 语句）"""

    def __init__(
        self,
        tracker: ProgressTracker,
        task_id: str,
        agent_id: str = None,
        message: str = None
    ):
        """
        Args:
            tracker: 进度跟踪器
            task_id: 任务ID
            agent_id: 智能体ID
            message: 用户消息
        """
        self.tracker = tracker
        self.task_id = task_id
        self.agent_id = agent_id
        self.message = message
        self.start_time = None

    def __enter__(self) -> 'ProgressContext':
        """进入上下文"""
        self.start_time = time.time()
        self.tracker.start_task(self.task_id, self.agent_id, self.message)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """退出上下文"""
        duration_ms = int((time.time() - self.start_time) * 1000)

        if exc_type is None:
            # 任务成功
            # 注意：这里不删除临时文件，由 complete_task 处理
            pass
        else:
            # 任务失败
            error = str(exc_val)
            self.tracker.fail_task(self.task_id, error)

        return False  # 不抑制异常


__all__ = [
    'ProgressTracker',
    'ProgressContext'
]
