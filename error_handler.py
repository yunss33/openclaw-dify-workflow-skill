# ============================================
# AI智能体连接器 V2 - 错误处理工具
# ============================================
# 功能：
# 1. 错误分类
# 2. 错误恢复建议
# 3. 错误日志

import json
import traceback
from typing import Dict, Any, Optional, Tuple
from datetime import datetime

from .status import ErrorType, AgentStatus


class ErrorHandler:
    """错误处理器"""

    # 错误类型映射
    ERROR_MAPPINGS = {
        # 网络错误
        "ConnectionError": ErrorType.NETWORK_ERROR,
        "requests.exceptions.ConnectionError": ErrorType.NETWORK_ERROR,
        "requests.exceptions.Timeout": ErrorType.TIMEOUT_ERROR,
        "socket.timeout": ErrorType.TIMEOUT_ERROR,
        "TimeoutError": ErrorType.TIMEOUT_ERROR,

        # 限流错误
        "RateLimitError": ErrorType.RATE_LIMIT_ERROR,
        "TooManyRequests": ErrorType.RATE_LIMIT_ERROR,
        "429": ErrorType.RATE_LIMIT_ERROR,

        # API 错误
        "APIError": ErrorType.API_ERROR,
        "APIException": ErrorType.API_ERROR,
        "500": ErrorType.API_ERROR,
        "502": ErrorType.API_ERROR,
        "503": ErrorType.API_ERROR,

        # 文件错误
        "FileNotFoundError": ErrorType.FILE_ERROR,
        "FileError": ErrorType.FILE_ERROR,
        "IOError": ErrorType.FILE_ERROR,

        # 验证错误
        "ValidationError": ErrorType.VALIDATION_ERROR,
        "ValueError": ErrorType.VALIDATION_ERROR,
        "KeyError": ErrorType.VALIDATION_ERROR,
    }

    # 恢复建议
    RECOVERY_SUGGESTIONS = {
        ErrorType.NETWORK_ERROR: [
            "检查网络连接",
            "稍后重试",
            "检查代理设置"
        ],
        ErrorType.TIMEOUT_ERROR: [
            "检查网络连接",
            "增加超时时间",
            "稍后重试"
        ],
        ErrorType.RATE_LIMIT_ERROR: [
            "等待 60 秒后重试",
            "降低请求频率",
            "联系技术支持提升限额"
        ],
        ErrorType.API_ERROR: [
            "检查 API 配置",
            "稍后重试",
            "联系技术支持"
        ],
        ErrorType.FILE_ERROR: [
            "检查文件路径",
            "确认文件存在",
            "检查文件权限"
        ],
        ErrorType.VALIDATION_ERROR: [
            "检查输入参数",
            "参考文档示例",
            "联系技术支持"
        ],
        ErrorType.UNKNOWN_ERROR: [
            "联系技术支持",
            "查看错误日志",
            "稍后重试"
        ]
    }

    @classmethod
    def classify_error(
        cls,
        error: Exception
    ) -> Tuple[ErrorType, str, str]:
        """
        分类错误

        Args:
            error: 异常对象

        Returns:
            (错误类型, 错误详情, 堆栈信息)
        """
        error_name = type(error).__name__
        error_module = type(error).__module__
        full_name = f"{error_module}.{error_name}"

        # 检查完整名称
        if full_name in cls.ERROR_MAPPINGS:
            error_type = cls.ERROR_MAPPINGS[full_name]
        # 检查错误名称
        elif error_name in cls.ERROR_MAPPINGS:
            error_type = cls.ERROR_MAPPINGS[error_name]
        # 检查错误消息
        elif str(error) in cls.ERROR_MAPPINGS:
            error_type = cls.ERROR_MAPPINGS[str(error)]
        else:
            error_type = ErrorType.UNKNOWN_ERROR

        # 错误详情
        error_detail = str(error)

        # 堆栈信息
        stack_trace = traceback.format_exc()

        return error_type, error_detail, stack_trace

    @classmethod
    def get_suggestion(
        cls,
        error_type: ErrorType
    ) -> str:
        """
        获取恢复建议

        Args:
            error_type: 错误类型

        Returns:
            恢复建议
        """
        suggestions = cls.RECOVERY_SUGGESTIONS.get(error_type, cls.RECOVERY_SUGGESTIONS[ErrorType.UNKNOWN_ERROR])
        return "\n".join([f"• {s}" for s in suggestions])

    @classmethod
    def handle_error(
        cls,
        error: Exception,
        task_id: str = None,
        agent_id: str = None
    ) -> Dict[str, Any]:
        """
        处理错误（标准化错误响应）

        Args:
            error: 异常对象
            task_id: 任务ID
            agent_id: 智能体ID

        Returns:
            错误响应字典
        """
        error_type, error_detail, stack_trace = cls.classify_error(error)

        response = {
            "status": AgentStatus.FAILED.value,
            "code": -1,
            "file_path": None,  # 需要外部提供
            "message": "任务失败",
            "emoji": "🔴",
            "metadata": {
                "task_id": task_id,
                "agent_id": agent_id,
                "timestamp": datetime.now().isoformat(),
                "error_type": error_type.value,
                "error_detail": error_detail,
                "suggestion": cls.get_suggestion(error_type)
            }
        }

        # 开发环境下返回堆栈
        import os
        if os.getenv('DEBUG', 'false').lower() == 'true':
            response["metadata"]["stack_trace"] = stack_trace

        return response

    @classmethod
    def create_error_file_content(
        cls,
        error: Exception,
        task_id: str = None,
        agent_id: str = None
    ) -> str:
        """
        创建错误文件内容

        Args:
            error: 异常对象
            task_id: 任务ID
            agent_id: 智能体ID

        Returns:
            错误文件内容
        """
        error_type, error_detail, stack_trace = cls.classify_error(error)

        lines = []
        lines.append("❌ 错误报告")
        lines.append("=" * 60)
        lines.append(f"时间: {datetime.now().isoformat()}")
        lines.append(f"任务ID: {task_id or 'N/A'}")
        lines.append(f"智能体: {agent_id or 'N/A'}")
        lines.append(f"错误类型: {error_type.value}")
        lines.append(f"错误详情: {error_detail}")
        lines.append("=" * 60)
        lines.append("")
        lines.append("💡 恢复建议")
        lines.append("-" * 60)
        lines.append(cls.get_suggestion(error_type))
        lines.append("-" * 60)
        lines.append("")
        lines.append("📋 堆栈信息")
        lines.append("-" * 60)
        lines.append(stack_trace)
        lines.append("-" * 60)

        return "\n".join(lines)


class ErrorLogger:
    """错误日志记录器"""

    def __init__(self, log_file: str = "/tmp/ai_agent_errors.log"):
        """
        Args:
            log_file: 日志文件路径
        """
        self.log_file = log_file

    def log_error(
        self,
        error: Exception,
        task_id: str = None,
        agent_id: str = None,
        context: Dict[str, Any] = None
    ):
        """
        记录错误日志

        Args:
            error: 异常对象
            task_id: 任务ID
            agent_id: 智能体ID
            context: 上下文信息
        """
        error_type, error_detail, _ = ErrorHandler.classify_error(error)

        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "task_id": task_id,
            "agent_id": agent_id,
            "error_type": error_type.value,
            "error_detail": error_detail,
            "context": context or {}
        }

        try:
            with open(self.log_file, 'a', encoding='utf-8') as f:
                f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def get_recent_errors(self, limit: int = 10) -> list:
        """
        获取最近的错误日志

        Args:
            limit: 限制数量

        Returns:
            错误日志列表
        """
        errors = []

        try:
            with open(self.log_file, 'r', encoding='utf-8') as f:
                for line in f:
                    errors.append(json.loads(line))
        except Exception:
            pass

        return errors[-limit:]


__all__ = [
    'ErrorHandler',
    'ErrorLogger'
]
