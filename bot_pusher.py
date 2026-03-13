# ============================================
# AI智能体连接器 V2 - 机器人身份推送器
# ============================================
# 功能：
# 1. 机器人身份推送（不是用户身份）
# 2. 构建推送内容（支持多媒体）
# 3. 推送到原对话

from typing import Dict, Any, Optional
from datetime import datetime


class BotPusher:
    """机器人身份推送器"""

    def __init__(self, channel: str = "feishu"):
        """
        Args:
            channel: 渠道（feishu）
        """
        self.channel = channel

    def push_result(
        self,
        result_json: Dict,
        target: str,
        reply_to: str = None
    ) -> Dict[str, Any]:
        """
        推送结果（机器人身份）

        Args:
            result_json: 结果JSON
            target: 目标（open_id 或 chat_id）
            reply_to: 回复的消息ID

        Returns:
            推送结果
        """
        # 构建推送内容
        content = self._build_content(result_json)

        # 推送（机器人身份）
        try:
            from message import send

            result = send(
                channel=self.channel,
                target=target,
                message=content,
                reply_to=reply_to
            )

            return {
                "success": True,
                "message": "推送成功",
                "result": result
            }

        except ImportError:
            # message 工具不可用，返回错误
            return {
                "success": False,
                "message": "message 工具不可用",
                "content": content
            }

        except Exception as e:
            # 推送失败
            return {
                "success": False,
                "message": f"推送失败: {str(e)}",
                "content": content
            }

    def _build_content(self, result_json: Dict) -> str:
        """
        构建推送内容

        Args:
            result_json: 结果JSON

        Returns:
            推送内容
        """
        status = result_json.get("status", "unknown")
        task_id = result_json.get("task_id")
        agent_id = result_json.get("agent_id")
        timestamp = result_json.get("timestamp")
        duration_ms = result_json.get("duration_ms", 0)

        # 头部信息
        lines = []
        lines.append("=" * 60)
        lines.append(f"任务ID: {task_id}")
        lines.append(f"智能体: {agent_id}")
        lines.append(f"完成时间: {timestamp}")
        if duration_ms > 0:
            lines.append(f"耗时: {duration_ms / 1000:.2f}秒")
        lines.append("=" * 60)
        lines.append("")

        # 成功
        if status == "success":
            # 文本结果
            result = result_json.get("result", {})
            text = result.get("text", "")

            if text:
                lines.append("📝 结果内容:")
                lines.append("-" * 60)
                lines.append(text)
                lines.append("-" * 60)
                lines.append("")

            # 多媒体资源
            resources = result_json.get("resources", {})

            # 文档
            documents = resources.get("documents", [])
            if documents:
                lines.append(f"📄 文档 ({len(documents)}个):")
                for doc in documents:
                    lines.append(f"  • {doc['name']} ({doc['file_size_human']})")
                lines.append("")

            # 图片
            images = resources.get("images", [])
            if images:
                lines.append(f"🖼️  图片 ({len(images)}张):")
                for img in images:
                    lines.append(f"  • {img['name']} ({img['file_size_human']})")
                lines.append("")

            # 音频
            audio = resources.get("audio", [])
            if audio:
                lines.append(f"🎵 音频 ({len(audio)}个):")
                for a in audio:
                    lines.append(f"  • {a['name']} ({a['file_size_human']})")
                lines.append("")

            # 视频
            video = resources.get("video", [])
            if video:
                lines.append(f"🎬 视频 ({len(video)}个):")
                for v in video:
                    lines.append(f"  • {v['name']} ({v['file_size_human']})")
                lines.append("")

            # 元数据
            metadata = result_json.get("metadata", {})
            lines.append("📊 统计信息:")
            lines.append(f"  • 字数: {metadata.get('word_count', 0)}")
            lines.append(f"  • 资源总数: {metadata.get('resources_count', 0)}")

        # 失败
        else:
            error = result_json.get("error", "未知错误")
            error_type = result_json.get("error_type", "unknown")

            lines.append("❌ 任务失败")
            lines.append("-" * 60)
            lines.append(f"错误类型: {error_type}")
            lines.append(f"错误信息: {error}")
            lines.append("-" * 60)

        return "\n".join(lines)

    def push_simple(
        self,
        message: str,
        target: str,
        reply_to: str = None,
        emoji: str = "✅"
    ) -> Dict[str, Any]:
        """
        推送简单消息

        Args:
            message: 消息内容
            target: 目标（open_id 或 chat_id）
            reply_to: 回复的消息ID
            emoji: 表情符号

        Returns:
            推送结果
        """
        # 构建推送内容
        content = f"{emoji} {message}"

        # 推送（机器人身份）
        try:
            from message import send

            result = send(
                channel=self.channel,
                target=target,
                message=content,
                reply_to=reply_to
            )

            return {
                "success": True,
                "message": "推送成功",
                "result": result
            }

        except ImportError:
            return {
                "success": False,
                "message": "message 工具不可用",
                "content": content
            }

        except Exception as e:
            return {
                "success": False,
                "message": f"推送失败: {str(e)}",
                "content": content
            }


__all__ = ['BotPusher']
