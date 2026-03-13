# ============================================
# 结果存储器
# ============================================
# 职责：将中台返回的长结果存到文件，避免龙虾处理长内容
#
# 流程：
# 1. 中台返回结果 → 存到 JSON 文件
# 2. 返回给龙虾：文件路径（简短）
# 3. 发送时读取文件内容

import os
import json
import time
from typing import Dict, Any, Optional
from datetime import datetime


class ResultStore:
    """
    结果存储器
    
    将中台返回的长结果存到文件，只返回文件路径给龙虾
    
    使用方式：
        store = ResultStore()
        
        # 存储结果
        file_path = store.save(result, task_id="task-xxx")
        # 返回给龙虾: f"结果已保存: {file_path}"
        
        # 读取结果
        result = store.load(file_path)
    """
    
    DEFAULT_DIR = "/tmp/openclaw/results"
    DEFAULT_TTL = 3600  # 1小时过期
    
    def __init__(self, base_dir: str = None, ttl: int = None):
        self.base_dir = base_dir or os.getenv("OPENCLAW_RESULT_DIR", self.DEFAULT_DIR)
        self.ttl = ttl or self.DEFAULT_TTL
        
        # 确保目录存在
        os.makedirs(self.base_dir, exist_ok=True)
    
    def save(
        self,
        result: str,
        task_id: str = None,
        metadata: Dict[str, Any] = None
    ) -> str:
        """
        保存结果到文件
        
        Args:
            result: 中台返回的结果内容
            task_id: 任务ID（可选）
            metadata: 额外元数据
        
        Returns:
            str: 文件路径
        """
        # 生成文件名
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"result_{timestamp}_{task_id or str(int(time.time()*1000))[-6:]}.json"
        file_path = os.path.join(self.base_dir, filename)
        
        # 构建存储内容
        data = {
            "content": result,
            "timestamp": datetime.now().isoformat(),
            "task_id": task_id,
            "metadata": metadata or {},
            "length": len(result)
        }
        
        # 写入文件
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        
        return file_path
    
    def load(self, file_path: str) -> Optional[str]:
        """
        从文件读取结果
        
        Args:
            file_path: 文件路径
        
        Returns:
            str: 结果内容，文件不存在时返回 None
        """
        if not os.path.exists(file_path):
            return None
        
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return data.get("content", "")
        except Exception:
            return None
    
    def get_info(self, file_path: str) -> Optional[Dict[str, Any]]:
        """
        获取结果信息（不含内容）
        
        Args:
            file_path: 文件路径
        
        Returns:
            dict: 文件信息
        """
        if not os.path.exists(file_path):
            return None
        
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            return {
                "file_path": file_path,
                "timestamp": data.get("timestamp"),
                "task_id": data.get("task_id"),
                "length": data.get("length"),
                "metadata": data.get("metadata", {})
            }
        except Exception:
            return None
    
    def cleanup_expired(self):
        """清理过期文件"""
        now = time.time()
        
        for filename in os.listdir(self.base_dir):
            if not filename.startswith("result_") or not filename.endswith(".json"):
                continue
            
            file_path = os.path.join(self.base_dir, filename)
            
            try:
                file_mtime = os.path.getmtime(file_path)
                if now - file_mtime > self.ttl:
                    os.remove(file_path)
            except Exception:
                pass


# 单例实例
_store_instance: Optional[ResultStore] = None


def get_result_store() -> ResultStore:
    """获取结果存储器单例"""
    global _store_instance
    if _store_instance is None:
        _store_instance = ResultStore()
    return _store_instance
