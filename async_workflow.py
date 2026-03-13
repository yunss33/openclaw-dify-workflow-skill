# ============================================
# AI智能体连接器 V2 - 异步工作流
# ============================================
# 功能：
# 1. 提交任务，立即返回
# 2. 后台等待任务完成
# 3. 自动推送结果（机器人身份）
# 4. 支持多媒体资源

import os
import time
import threading
from typing import Dict, Any, List, Optional

from .status import AgentStatus, BridgeResult
from .storage import ResultStorage
from .bot_pusher import BotPusher


class AsyncWorkflow:
    """
    异步工作流

    核心特性：
    1. 提交任务，立即返回（🔄 PENDING）
    2. AI云不阻塞，工作结束
    3. 后台等待任务完成
    4. 完成后自动推送（机器人身份）
    """

    def __init__(self, bridge, storage: ResultStorage = None, pusher: BotPusher = None):
        """
        Args:
            bridge: AgentBridge 实例
            storage: ResultStorage 实例（可选）
            pusher: BotPusher 实例（可选）
        """
        self.bridge = bridge
        self.storage = storage or ResultStorage()
        self.pusher = pusher or BotPusher()

    def submit_and_wait(
        self,
        message: str,
        agent_id: str = None,
        files: List[Dict] = None,
        inputs: Dict = None,
        user_open_id: str = None,
        chat_id: str = None,
        message_id: str = None
    ) -> Dict[str, Any]:
        """
        提交任务并等待完成（自动推送）

        Args:
            message: 用户消息
            agent_id: 智能体ID
            files: 文件列表
            inputs: 额外参数
            user_open_id: 飞书用户 open_id
            chat_id: 飞书群聊 ID
            message_id: 飞书原消息 ID

        Returns:
            立即返回（🔄 PENDING）
        """
        # 1. 提交异步任务
        result = self.bridge.chat_async(
            message=message,
            agent_id=agent_id,
            files=files,
            inputs=inputs,
            user_open_id=user_open_id,
            chat_id=chat_id,
            message_id=message_id
        )

        # 2. 立即返回（AI云工作结束）
        if result["emoji"] == "🔄":
            task_id = result["metadata"]["task_id"]

            # 3. 后台等待任务完成（AI云不阻塞）
            # 使用线程在后台执行
            thread = threading.Thread(
                target=self._wait_and_push,
                args=(task_id, user_open_id, chat_id, message_id, agent_id)
            )
            thread.daemon = True
            thread.start()

            # 更新返回信息
            result["message"] = "任务已提交，完成后将自动推送"

        return result

    def _wait_and_push(
        self,
        task_id: str,
        user_open_id: str = None,
        chat_id: str = None,
        message_id: str = None,
        agent_id: str = None
    ):
        """
        等待任务完成并推送（后台执行）

        Args:
            task_id: 任务ID
            user_open_id: 飞书用户 open_id
            chat_id: 飞书群聊 ID
            message_id: 飞书原消息 ID
            agent_id: 智能体ID
        """
        try:
            # 轮询任务状态
            max_attempts = 600  # 最多600次（20分钟）
            attempt = 0

            while attempt < max_attempts:
                attempt += 1

                # 查询任务状态
                status = self.bridge.get_task_status(task_id)

                # 任务完成（🟢 SUCCESS）
                if status["emoji"] == "🟢":
                    print(f"[AsyncWorkflow] 任务完成: {task_id}")
                    self._push_success(task_id, user_open_id, chat_id, message_id)
                    break

                # 任务失败（🔴 FAILED）
                elif status["emoji"] == "🔴":
                    print(f"[AsyncWorkflow] 任务失败: {task_id}")
                    self._push_failure(task_id, user_open_id, chat_id, message_id, status)
                    break

                # 继续等待
                else:
                    # 每2秒检查一次
                    time.sleep(2)

            # 超时
            if attempt >= max_attempts:
                print(f"[AsyncWorkflow] 任务超时: {task_id}")
                self._push_timeout(task_id, user_open_id, chat_id, message_id)

        except Exception as e:
            # 异常处理
            print(f"[AsyncWorkflow] 异常: {task_id} - {str(e)}")
            self._push_exception(task_id, user_open_id, chat_id, message_id, e)

    def _push_success(
        self,
        task_id: str,
        user_open_id: str = None,
        chat_id: str = None,
        message_id: str = None
    ):
        """
        推送成功结果

        Args:
            task_id: 任务ID
            user_open_id: 飞书用户 open_id
            chat_id: 飞书群聊 ID
            message_id: 飞书原消息 ID
        """
        try:
            # 读取结果
            result_file = os.path.join(
                self.storage.output_dir,
                f"{task_id}.json"
            )

            if not os.path.exists(result_file):
                print(f"[AsyncWorkflow] 结果文件不存在: {result_file}")
                return

            result_json = self.storage.load_result(result_file)

            # 机器人身份推送
            target = user_open_id or chat_id

            push_result = self.pusher.push_result(
                result_json=result_json,
                target=target,
                reply_to=message_id
            )

            if push_result.get("success"):
                print(f"[AsyncWorkflow] 推送成功: {task_id}")
            else:
                print(f"[AsyncWorkflow] 推送失败: {task_id} - {push_result.get('message')}")

        except Exception as e:
            print(f"[AsyncWorkflow] 推送异常: {task_id} - {str(e)}")

    def _push_failure(
        self,
        task_id: str,
        user_open_id: str = None,
        chat_id: str = None,
        message_id: str = None,
        status: Dict = None
    ):
        """
        推送失败结果

        Args:
            task_id: 任务ID
            user_open_id: 飞书用户 open_id
            chat_id: 飞书群聊 ID
            message_id: 飞书原消息 ID
            status: 任务状态
        """
        try:
            # 构建错误信息
            error_detail = status.get("metadata", {}).get("error_detail", "未知错误")

            # 机器人身份推送
            target = user_open_id or chat_id

            push_result = self.pusher.push_simple(
                message=f"任务失败\n\n{error_detail}",
                target=target,
                reply_to=message_id,
                emoji="🔴"
            )

            if push_result.get("success"):
                print(f"[AsyncWorkflow] 失败通知已推送: {task_id}")
            else:
                print(f"[AsyncWorkflow] 失败通知推送失败: {task_id}")

        except Exception as e:
            print(f"[AsyncWorkflow] 失败通知推送异常: {task_id} - {str(e)}")

    def _push_timeout(
        self,
        task_id: str,
        user_open_id: str = None,
        chat_id: str = None,
        message_id: str = None
    ):
        """
        推送超时结果

        Args:
            task_id: 任务ID
            user_open_id: 飞书用户 open_id
            chat_id: 飞书群聊 ID
            message_id: 飞书原消息 ID
        """
        try:
            # 机器人身份推送
            target = user_open_id or chat_id

            push_result = self.pusher.push_simple(
                message=f"任务超时（超过20分钟）\n\n任务ID: {task_id}",
                target=target,
                reply_to=message_id,
                emoji="⏱️"
            )

            if push_result.get("success"):
                print(f"[AsyncWorkflow] 超时通知已推送: {task_id}")
            else:
                print(f"[AsyncWorkflow] 超时通知推送失败: {task_id}")

        except Exception as e:
            print(f"[AsyncWorkflow] 超时通知推送异常: {task_id} - {str(e)}")

    def _push_exception(
        self,
        task_id: str,
        user_open_id: str = None,
        chat_id: str = None,
        message_id: str = None,
        exception: Exception = None
    ):
        """
        推送异常结果

        Args:
            task_id: 任务ID
            user_open_id: 飞书用户 open_id
            chat_id: 飞书群聊 ID
            message_id: 飞书原消息 ID
            exception: 异常对象
        """
        try:
            # 构建异常信息
            error_msg = f"任务执行异常\n\n{str(exception)}"

            # 机器人身份推送
            target = user_open_id or chat_id

            push_result = self.pusher.push_simple(
                message=error_msg,
                target=target,
                reply_to=message_id,
                emoji="🔴"
            )

            if push_result.get("success"):
                print(f"[AsyncWorkflow] 异常通知已推送: {task_id}")
            else:
                print(f"[AsyncWorkflow] 异常通知推送失败: {task_id}")

        except Exception as e:
            print(f"[AsyncWorkflow] 异常通知推送异常: {task_id} - {str(e)}")


__all__ = ['AsyncWorkflow']
