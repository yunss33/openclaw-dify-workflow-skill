# ============================================
# AI智能体连接器 V2 - 状态查询接口
# ============================================
# 功能：
# 1. 查询任务状态
# 2. 返回进度信息
# 3. 返回预估完成时间

import os
import json
import time
from typing import Dict, Any, Optional, List
from datetime import datetime

from .status import AgentStatus
from .storage import ResultStorage


class StatusQuery:
    """状态查询接口"""

    def __init__(self, bridge, storage: ResultStorage = None):
        """
        Args:
            bridge: AgentBridge 实例
            storage: ResultStorage 实例（可选）
        """
        self.bridge = bridge
        self.storage = storage or ResultStorage()

    def query_status(
        self,
        task_id: str,
        include_progress: bool = True
    ) -> Dict[str, Any]:
        """
        查询任务状态

        Args:
            task_id: 任务ID
            include_progress: 是否包含进度信息

        Returns:
            状态信息字典
            {
                "status": "pending" | "success" | "failed" | "timeout",
                "emoji": "🔄" | "🟢" | "🔴" | "⏱️",
                "code": 1 | 0 | -1 | -2,
                "message": "任务状态描述",
                "task_id": "task_xxx",
                "agent_id": "text_polish",
                "submit_time": "2026-03-13T08:00:00",
                "duration_seconds": 120,
                "progress": {
                    "percentage": 50,
                    "current_step": "生成内容中...",
                    "steps_completed": 2,
                    "steps_total": 4
                },
                "result": {
                    "has_result": true,
                    "file_path": "/tmp/ai_agent_output/task_xxx.json"
                },
                "error": {
                    "has_error": false,
                    "error_type": null,
                    "error_message": null
                },
                "eta": {
                    "estimated_remaining_seconds": 60
                }
            }
        """
        from datetime import datetime

        # 1. 查询中台任务状态
        platform_status = self.bridge.get_task_status(task_id)

        # 2. 构建返回信息
        status_info = {
            "task_id": task_id,
            "status": platform_status.get("status", "unknown"),
            "emoji": platform_status.get("emoji", "❓"),
            "code": platform_status.get("code", -1),
            "message": platform_status.get("message", "未知状态"),
            "agent_id": platform_status.get("metadata", {}).get("agent_id"),
            "submit_time": platform_status.get("metadata", {}).get("timestamp"),
            "duration_seconds": 0,
            "progress": None,
            "result": {
                "has_result": False,
                "file_path": None
            },
            "error": {
                "has_error": False,
                "error_type": None,
                "error_message": None
            },
            "eta": None
        }

        # 3. 计算耗时
        if status_info["submit_time"]:
            submit_time = datetime.fromisoformat(status_info["submit_time"])
            now = datetime.now()
            duration = (now - submit_time).total_seconds()
            status_info["duration_seconds"] = int(duration)

        # 4. 根据状态补充信息
        emoji = status_info["emoji"]

        # 处理中（🔄 PENDING）
        if emoji == "🔄":
            status_info["message"] = "任务处理中"

            # 进度信息
            if include_progress:
                progress = platform_status.get("metadata", {}).get("progress", 0)
                status_info["progress"] = {
                    "percentage": progress,
                    "current_step": self._get_progress_step(progress),
                    "steps_completed": int(progress / 25),
                    "steps_total": 4
                }

                # 预估剩余时间
                if progress > 0:
                    elapsed = status_info["duration_seconds"]
                    remaining = (elapsed / progress) * (100 - progress)
                    status_info["eta"] = {
                        "estimated_remaining_seconds": int(remaining)
                    }

        # 完成（🟢 SUCCESS）
        elif emoji == "🟢":
            status_info["message"] = "任务完成"

            # 检查结果文件
            result_file = os.path.join(
                self.storage.output_dir,
                f"{task_id}.json"
            )

            if os.path.exists(result_file):
                status_info["result"] = {
                    "has_result": True,
                    "file_path": result_file
                }

                # 读取结果摘要
                try:
                    result_json = self.storage.load_result(result_file)
                    status_info["result"]["summary"] = {
                        "text_length": len(result_json.get("result", {}).get("text", "")),
                        "resources_count": result_json.get("metadata", {}).get("resources_count", 0)
                    }
                except Exception:
                    pass

        # 失败（🔴 FAILED）
        elif emoji == "🔴":
            status_info["message"] = "任务失败"

            # 错误信息
            error_detail = platform_status.get("metadata", {}).get("error_detail")
            error_type = platform_status.get("metadata", {}).get("error_type")

            status_info["error"] = {
                "has_error": True,
                "error_type": error_type,
                "error_message": error_detail
            }

            # 检查错误文件
            error_file = os.path.join(
                self.storage.output_dir,
                f"error_{task_id}.json"
            )

            if os.path.exists(error_file):
                status_info["error"]["file_path"] = error_file

        # 超时（⏱️ TIMEOUT）
        elif emoji == "⏱️":
            status_info["message"] = "任务超时"

        return status_info

    def query_batch(
        self,
        task_ids: List[str]
    ) -> List[Dict[str, Any]]:
        """
        批量查询任务状态

        Args:
            task_ids: 任务ID列表

        Returns:
            状态信息列表
        """
        results = []

        for task_id in task_ids:
            try:
                status = self.query_status(task_id)
                results.append(status)
            except Exception as e:
                results.append({
                    "task_id": task_id,
                    "status": "error",
                    "emoji": "❓",
                    "message": f"查询失败: {str(e)}"
                })

        return results

    def get_active_tasks(
        self,
        max_age_seconds: int = 3600
    ) -> List[Dict[str, Any]]:
        """
        获取活跃任务列表

        Args:
            max_age_seconds: 最大存活时间（秒）

        Returns:
            活跃任务列表
        """
        active_tasks = []

        # 扫描输出目录
        output_dir = self.storage.output_dir

        if not os.path.exists(output_dir):
            return active_tasks

        now = time.time()

        for filename in os.listdir(output_dir):
            # 结果文件（已完成）
            if filename.endswith(".json") and not filename.startswith("error_"):
                task_id = filename.replace(".json", "")
                file_path = os.path.join(output_dir, filename)

                try:
                    file_mtime = os.path.getmtime(file_path)
                    age_seconds = now - file_mtime

                    if age_seconds < max_age_seconds:
                        # 查询状态
                        status = self.query_status(task_id)
                        active_tasks.append(status)
                except Exception:
                    pass

        return active_tasks

    def _get_progress_step(self, progress: int) -> str:
        """
        根据进度获取当前步骤

        Args:
            progress: 进度（0-100）

        Returns:
            当前步骤描述
        """
        if progress < 25:
            return "提交任务..."
        elif progress < 50:
            return "处理中..."
        elif progress < 75:
            return "生成内容..."
        elif progress < 100:
            return "准备返回..."
        else:
            return "即将完成"


__all__ = ['StatusQuery']
