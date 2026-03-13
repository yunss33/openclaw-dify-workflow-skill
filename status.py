# ============================================
# AI智能体连接器 V2 - 增强版状态管理
# ============================================
# 优化内容：
# 1. 添加进度跟踪
# 2. 添加错误分类
# 3. 完善元数据
# 4. 增强亮灯机制

from enum import Enum
from typing import Dict, Any, Optional
from datetime import datetime
import json
import os


class AgentStatus(Enum):
    """智能体状态（带亮灯机制）"""
    SUCCESS = "success"       # 🟢 成功
    PARTIAL = "partial"       # 🟡 部分成功
    FAILED = "failed"         # 🔴 失败
    TIMEOUT = "timeout"       # ⏱️ 超时
    RATE_LIMIT = "rate_limit" # 🚫 限流
    PENDING = "pending"       # 🔄 处理中


class ErrorType(Enum):
    """错误类型分类"""
    NETWORK_ERROR = "network_error"           # 网络错误
    TIMEOUT_ERROR = "timeout_error"           # 超时错误
    RATE_LIMIT_ERROR = "rate_limit_error"     # 限流错误
    API_ERROR = "api_error"                   # API 错误
    FILE_ERROR = "file_error"                 # 文件错误
    VALIDATION_ERROR = "validation_error"     # 验证错误
    UNKNOWN_ERROR = "unknown_error"           # 未知错误


class BridgeResult:
    """标准返回结果（增强版）"""

    def __init__(
        self,
        status: AgentStatus,
        code: int,
        file_path: str,
        message: str,
        metadata: Dict[str, Any] = None,
        error_type: Optional[ErrorType] = None,
        error_detail: Optional[str] = None,
        suggestion: Optional[str] = None
    ):
        """
        Args:
            status: 状态（成功/失败等）
            code: 状态码（0=成功, 1=部分成功, -1=失败, -2=超时, -3=限流, 1=处理中）
            file_path: 结果文件路径
            message: 简短描述
            metadata: 额外信息（任务ID、时间戳、耗时等）
            error_type: 错误类型（失败时）
            error_detail: 错误详情（失败时）
            suggestion: 恢复建议（失败时）
        """
        self.status = status
        self.code = code
        self.file_path = file_path
        self.message = message
        self.metadata = metadata or {}
        self.error_type = error_type
        self.error_detail = error_detail
        self.suggestion = suggestion

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典（标准化返回格式）"""
        result = {
            "status": self.status.value,
            "code": self.code,
            "file_path": self.file_path,
            "message": self.message,
            "emoji": self.emoji,
            "metadata": self.metadata
        }

        # 添加错误信息（仅失败时）
        if self.status == AgentStatus.FAILED:
            if self.error_type:
                result["error_type"] = self.error_type.value
            if self.error_detail:
                result["error_detail"] = self.error_detail
            if self.suggestion:
                result["suggestion"] = self.suggestion

        return result

    @property
    def emoji(self) -> str:
        """状态 emoji（亮灯机制）"""
        emojis = {
            AgentStatus.SUCCESS: "🟢",
            AgentStatus.PARTIAL: "🟡",
            AgentStatus.FAILED: "🔴",
            AgentStatus.TIMEOUT: "⏱️",
            AgentStatus.RATE_LIMIT: "🚫",
            AgentStatus.PENDING: "🔄"
        }
        return emojis.get(self.status, "❓")

    @property
    def is_success(self) -> bool:
        """是否成功"""
        return self.code == 0

    @property
    def is_partial(self) -> bool:
        """是否部分成功"""
        return self.code == 1

    @property
    def is_failed(self) -> bool:
        """是否失败"""
        return self.code < 0

    def __repr__(self) -> str:
        return f"{self.emoji} {self.message} (code={self.code}, file={self.file_path})"


class ResultFile:
    """增强版结果文件管理"""

    def __init__(
        self,
        output_dir: str = "/tmp/ai_agent_output",
        prefix: str = "result",
        enable_compression: bool = True,
        compression_threshold: int = 102400  # 100KB
    ):
        """
        Args:
            output_dir: 输出目录
            prefix: 文件名前缀
            enable_compression: 是否启用压缩
            compression_threshold: 压缩阈值（字节）
        """
        import os
        self.output_dir = output_dir
        self.prefix = prefix
        self.enable_compression = enable_compression
        self.compression_threshold = compression_threshold

        # 确保目录存在
        os.makedirs(output_dir, exist_ok=True)

    def generate_filename(
        self,
        task_id: str = None,
        file_type: str = "txt"
    ) -> str:
        """
        生成唯一文件名

        Args:
            task_id: 任务ID（可选）
            file_type: 文件类型（txt/json/md）

        Returns:
            文件名
        """
        import time

        if task_id is None:
            task_id = f"task_{int(time.time() * 1000)}"

        return f"{self.prefix}_{task_id}.{file_type}"

    def save(
        self,
        content: str,
        task_id: str = None,
        error: bool = False,
        file_type: str = "txt",
        metadata: Dict[str, Any] = None
    ) -> str:
        """
        保存内容到文件（增强版）

        Args:
            content: 文件内容
            task_id: 任务ID（可选）
            error: 是否是错误文件
            file_type: 文件类型（txt/json/md）
            metadata: 元数据（任务ID、时间戳等）

        Returns:
            文件路径
        """
        import os
        from datetime import datetime

        # 生成文件名
        if error:
            filename = f"error_{task_id or int(os.times()[4])}.{file_type}"
        else:
            filename = self.generate_filename(task_id, file_type)

        # 完整路径
        file_path = os.path.join(self.output_dir, filename)

        # 构建文件内容
        file_content = self._build_content(
            content=content,
            error=error,
            metadata=metadata
        )

        # 写入文件
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(file_content)

        # 大文件压缩
        if self.enable_compression and len(file_content.encode('utf-8')) > self.compression_threshold:
            try:
                import gzip
                gz_path = f"{file_path}.gz"
                with open(file_path, 'rb') as f_in:
                    with gzip.open(gz_path, 'wb') as f_out:
                        f_out.write(f_in.read())
                # 删除原文件，保留压缩文件
                os.remove(file_path)
                return gz_path
            except Exception:
                # 压缩失败，返回原文件
                pass

        return file_path

    def _build_content(
        self,
        content: str,
        error: bool,
        metadata: Dict[str, Any] = None
    ) -> str:
        """
        构建文件内容

        Args:
            content: 原始内容
            error: 是否是错误文件
            metadata: 元数据

        Returns:
            构建后的文件内容
        """
        lines = []

        # 错误文件头部
        if error:
            lines.append("❌ 错误信息")
            lines.append(f"时间: {datetime.now().isoformat()}")
            lines.append("=" * 60)
            lines.append("")

        # 元数据
        if metadata:
            lines.append("📋 元数据")
            lines.append("-" * 60)
            for key, value in metadata.items():
                if isinstance(value, (dict, list)):
                    lines.append(f"{key}: {json.dumps(value, ensure_ascii=False)}")
                else:
                    lines.append(f"{key}: {value}")
            lines.append("-" * 60)
            lines.append("")

        # 内容
        lines.append(content)

        return "\n".join(lines)

    def read(self, file_path: str) -> str:
        """
        读取文件内容（支持自动解压）

        Args:
            file_path: 文件路径

        Returns:
            文件内容
        """
        import gzip

        # 检查是否是压缩文件
        if file_path.endswith('.gz'):
            try:
                with gzip.open(file_path, 'rt', encoding='utf-8') as f:
                    return f.read()
            except Exception:
                # 解压失败，尝试直接读取
                pass

        # 普通文件
        with open(file_path, 'r', encoding='utf-8') as f:
            return f.read()

    def exists(self, file_path: str) -> bool:
        """
        检查文件是否存在

        Args:
            file_path: 文件路径

        Returns:
            是否存在
        """
        import os
        return os.path.exists(file_path)

    def get_file_info(self, file_path: str) -> Dict[str, Any]:
        """
        获取文件信息

        Args:
            file_path: 文件路径

        Returns:
            文件信息（大小、修改时间等）
        """
        import os

        if not self.exists(file_path):
            return {}

        stat = os.stat(file_path)

        return {
            "path": file_path,
            "size_bytes": stat.st_size,
            "size_human": self._human_size(stat.st_size),
            "modified_time": datetime.fromtimestamp(stat.st_mtime).isoformat(),
            "is_compressed": file_path.endswith('.gz')
        }

    def _human_size(self, size_bytes: int) -> str:
        """
        转换为人类可读的文件大小

        Args:
            size_bytes: 字节数

        Returns:
            人类可读的大小
        """
        for unit in ['B', 'KB', 'MB', 'GB']:
            if size_bytes < 1024.0:
                return f"{size_bytes:.2f} {unit}"
            size_bytes /= 1024.0
        return f"{size_bytes:.2f} TB"


__all__ = [
    'AgentStatus',
    'ErrorType',
    'BridgeResult',
    'ResultFile'
]
