# ============================================
# AI智能体连接器 V2 - 多媒体结果存储
# ============================================
# 功能：
# 1. 保存文本结果
# 2. 保存多媒体资源（文档、图片、PDF、视频、音频）
# 3. JSON格式标准化
# 4. 资源统一管理

import os
import json
import time
from typing import Dict, Any, List, Optional
from datetime import datetime


class ResultStorage:
    """结果存储（支持多媒体）"""

    def __init__(
        self,
        output_dir: str = "/tmp/ai_agent_output",
        enable_compression: bool = True
    ):
        """
        Args:
            output_dir: 输出目录
            enable_compression: 是否启用压缩
        """
        self.output_dir = output_dir
        self.enable_compression = enable_compression

        # 确保目录存在
        os.makedirs(output_dir, exist_ok=True)

        # 资源子目录
        self.resources_dir = os.path.join(output_dir, "resources")
        os.makedirs(self.resources_dir, exist_ok=True)

    def save_result(
        self,
        task_id: str,
        agent_id: str,
        text: str,
        resources: List[Dict] = None,
        metadata: Dict = None,
        duration_ms: int = 0
    ) -> str:
        """
        保存结果（JSON格式）

        Args:
            task_id: 任务ID
            agent_id: 智能体ID
            text: 文本结果
            resources: 资源列表（文档、图片、音频、视频）
            metadata: 元数据
            duration_ms: 耗时（毫秒）

        Returns:
            结果文件路径（JSON）
        """
        # 保存多媒体资源
        saved_resources = []

        if resources:
            for resource in resources:
                saved = self._save_resource(
                    resource,
                    task_id=task_id
                )
                saved_resources.append(saved)

        # 构建结果JSON
        result_json = {
            "status": "success",
            "task_id": task_id,
            "agent_id": agent_id,
            "timestamp": datetime.now().isoformat(),
            "duration_ms": duration_ms,
            "result": {
                "text": text,
                "html": self._markdown_to_html(text),
                "markdown": text
            },
            "resources": {
                "documents": [r for r in saved_resources if r["type"] in ["pdf", "docx", "txt"]],
                "images": [r for r in saved_resources if r["type"] in ["png", "jpg", "jpeg", "gif", "webp"]],
                "audio": [r for r in saved_resources if r["type"] in ["mp3", "wav", "m4a", "aac"]],
                "video": [r for r in saved_resources if r["type"] in ["mp4", "mov", "avi", "mkv"]]
            },
            "metadata": metadata or {}
        }

        # 添加元数据统计
        result_json["metadata"]["word_count"] = len(text)
        result_json["metadata"]["resources_count"] = len(saved_resources)
        result_json["metadata"]["documents_count"] = len(result_json["resources"]["documents"])
        result_json["metadata"]["images_count"] = len(result_json["resources"]["images"])
        result_json["metadata"]["audio_count"] = len(result_json["resources"]["audio"])
        result_json["metadata"]["video_count"] = len(result_json["resources"]["video"])

        # 保存JSON文件
        json_file = os.path.join(self.output_dir, f"{task_id}.json")
        with open(json_file, 'w', encoding='utf-8') as f:
            json.dump(result_json, f, ensure_ascii=False, indent=2)

        return json_file

    def _save_resource(
        self,
        resource: Dict,
        task_id: str
    ) -> Dict:
        """
        保存单个资源

        Args:
            resource: 资源信息
            task_id: 任务ID

        Returns:
            保存后的资源信息
        """
        file_bytes = resource.get("bytes")
        file_name = resource.get("name", "resource")
        file_type = resource.get("type", "unknown")

        # 生成文件名
        timestamp = int(time.time())
        ext = self._get_extension(file_type)
        filename = f"{task_id}_{timestamp}.{ext}"
        file_path = os.path.join(self.resources_dir, filename)

        # 保存文件
        with open(file_path, 'wb') as f:
            f.write(file_bytes)

        # 返回资源信息
        return {
            "type": file_type,
            "file_path": file_path,
            "file_size": len(file_bytes),
            "file_size_human": self._human_size(len(file_bytes)),
            "url": f"file://{file_path}",
            "name": file_name,
            "filename": filename
        }

    def load_result(self, json_file: str) -> Dict:
        """
        加载结果

        Args:
            json_file: JSON文件路径

        Returns:
            结果字典
        """
        with open(json_file, 'r', encoding='utf-8') as f:
            return json.load(f)

    def save_error(
        self,
        task_id: str,
        agent_id: str,
        error: str,
        error_type: str = "unknown"
    ) -> str:
        """
        保存错误信息

        Args:
            task_id: 任务ID
            agent_id: 智能体ID
            error: 错误信息
            error_type: 错误类型

        Returns:
            错误文件路径
        """
        error_json = {
            "status": "failed",
            "task_id": task_id,
            "agent_id": agent_id,
            "timestamp": datetime.now().isoformat(),
            "error": error,
            "error_type": error_type
        }

        # 保存JSON文件
        json_file = os.path.join(self.output_dir, f"error_{task_id}.json")
        with open(json_file, 'w', encoding='utf-8') as f:
            json.dump(error_json, f, ensure_ascii=False, indent=2)

        return json_file

    def _get_extension(self, file_type: str) -> str:
        """获取文件扩展名"""
        extensions = {
            "pdf": "pdf",
            "docx": "docx",
            "doc": "doc",
            "txt": "txt",
            "png": "png",
            "jpg": "jpg",
            "jpeg": "jpeg",
            "gif": "gif",
            "webp": "webp",
            "mp3": "mp3",
            "wav": "wav",
            "m4a": "m4a",
            "aac": "aac",
            "mp4": "mp4",
            "mov": "mov",
            "avi": "avi",
            "mkv": "mkv"
        }
        return extensions.get(file_type, "bin")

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

    def _markdown_to_html(self, markdown: str) -> str:
        """
        Markdown 转 HTML（简单实现）

        Args:
            markdown: Markdown文本

        Returns:
            HTML文本
        """
        try:
            import markdown
            return markdown.markdown(markdown)
        except ImportError:
            # 简单替换
            html = markdown
            html = html.replace('# ', '<h1>').replace('\n', '</h1>\n')
            html = html.replace('## ', '<h2>').replace('\n', '</h2>\n')
            html = html.replace('### ', '<h3>').replace('\n', '</h3>\n')
            html = html.replace('**', '<strong>').replace('**', '</strong>')
            html = html.replace('*', '<em>').replace('*', '</em>')
            html = html.replace('\n', '<br>')
            return html


__all__ = ['ResultStorage']
