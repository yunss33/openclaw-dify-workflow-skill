# ============================================
# AI智能体连接器 2.0 - 政策管理器
# ============================================
# 三大政策：
# 1. 功能政策 (Feature Policy) - 控制功能可用性
# 2. 返回结果政策 (Result Policy) - 控制结果格式
# 3. 连接池政策 (Connection Policy) - 控制连接行为

import os
import time
import threading
from typing import Dict, Any, List, Optional, Callable
from dataclasses import dataclass, field
from functools import wraps
from datetime import datetime, timedelta


@dataclass
class FeaturePolicy:
    """功能政策配置"""
    sync_call_enabled: bool = True
    async_call_enabled: bool = True
    file_upload_enabled: bool = True
    task_query_enabled: bool = True
    list_agents_enabled: bool = True
    
    # 智能体访问控制
    agent_access_mode: str = "open"  # open | whitelist | blacklist
    agent_whitelist: List[str] = field(default_factory=list)
    agent_blacklist: List[str] = field(default_factory=list)
    
    # 调用限制
    max_calls_per_minute: int = 0  # 0=无限制
    max_calls_per_day: int = 0
    max_concurrent_tasks: int = 10
    
    # 运行时状态
    _call_history: List[float] = field(default_factory=list)
    _concurrent_tasks: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock)
    
    def is_feature_enabled(self, feature: str) -> tuple:
        """检查功能是否启用"""
        feature_map = {
            "sync_call": self.sync_call_enabled,
            "async_call": self.async_call_enabled,
            "file_upload": self.file_upload_enabled,
            "task_query": self.task_query_enabled,
            "list_agents": self.list_agents_enabled,
        }
        enabled = feature_map.get(feature, True)
        return enabled, None if enabled else f"功能 {feature} 已禁用"
    
    def check_agent_access(self, agent_id: str) -> tuple:
        """检查智能体访问权限"""
        if self.agent_access_mode == "open":
            return True, None
        elif self.agent_access_mode == "whitelist":
            if agent_id in self.agent_whitelist:
                return True, None
            return False, f"智能体 {agent_id} 不在白名单中"
        elif self.agent_access_mode == "blacklist":
            if agent_id in self.agent_blacklist:
                return False, f"智能体 {agent_id} 已被禁用"
            return True, None
        return True, None
    
    def check_rate_limit(self) -> tuple:
        """检查调用频率限制"""
        with self._lock:
            now = time.time()
            
            # 清理过期记录
            self._call_history = [t for t in self._call_history if now - t < 86400]
            
            # 检查每日限制
            if self.max_calls_per_day > 0:
                today_calls = len([t for t in self._call_history if now - t < 86400])
                if today_calls >= self.max_calls_per_day:
                    return False, "已达每日调用上限"
            
            # 检查每分钟限制
            if self.max_calls_per_minute > 0:
                minute_calls = len([t for t in self._call_history if now - t < 60])
                if minute_calls >= self.max_calls_per_minute:
                    return False, "请求过于频繁，请稍后再试"
            
            # 记录本次调用
            self._call_history.append(now)
            return True, None
    
    def check_concurrent_limit(self) -> tuple:
        """检查并发任务限制"""
        with self._lock:
            if self._concurrent_tasks >= self.max_concurrent_tasks:
                return False, f"并发任务数已达上限 ({self.max_concurrent_tasks})"
            return True, None
    
    def acquire_task_slot(self):
        """获取任务槽位"""
        with self._lock:
            self._concurrent_tasks += 1
    
    def release_task_slot(self):
        """释放任务槽位"""
        with self._lock:
            self._concurrent_tasks = max(0, self._concurrent_tasks - 1)


@dataclass
class ResultPolicy:
    """返回结果政策配置"""
    max_result_length: int = 50000
    truncate_strategy: str = "truncate"  # truncate | split | none
    truncate_suffix: str = "\n...[结果已截断]"
    
    # 错误格式
    error_include_details: bool = True
    error_include_stack_trace: bool = False
    error_prefix: str = "[错误]"
    
    # 元数据
    metadata_enabled: bool = True
    metadata_fields: List[str] = field(default_factory=lambda: [
        "task_id", "agent_id", "agent_name", "elapsed_seconds", 
        "started_at", "completed_at"
    ])
    
    # 成功格式
    add_agent_source: bool = True
    source_template: str = "【{agent_name}】\n{result}"
    
    def format_result(self, result: str, agent_name: str = "", metadata: Dict = None) -> str:
        """格式化返回结果"""
        # 处理截断
        if self.max_result_length > 0 and len(result) > self.max_result_length:
            if self.truncate_strategy == "truncate":
                result = result[:self.max_result_length] + self.truncate_suffix
            # split 策略需要调用方处理分片
        
        # 添加来源标识
        if self.add_agent_source and agent_name:
            result = self.source_template.format(agent_name=agent_name, result=result)
        
        # 添加元数据
        if self.metadata_enabled and metadata:
            meta_str = self._format_metadata(metadata)
            if meta_str:
                result = f"{result}\n\n---\n{meta_str}"
        
        return result
    
    def format_error(self, error_msg: str, details: str = None) -> str:
        """格式化错误信息"""
        msg = f"{self.error_prefix} {error_msg}"
        if self.error_include_details and details:
            msg = f"{msg}\n详情: {details}"
        return msg
    
    def _format_metadata(self, metadata: Dict) -> str:
        """格式化元数据"""
        fields = []
        field_names = {
            "task_id": "任务ID",
            "agent_id": "智能体ID",
            "agent_name": "智能体",
            "elapsed_seconds": "耗时",
            "started_at": "开始时间",
            "completed_at": "完成时间",
        }
        
        for key in self.metadata_fields:
            if key in metadata and metadata[key] is not None:
                name = field_names.get(key, key)
                value = metadata[key]
                if key == "elapsed_seconds":
                    value = f"{value}秒"
                fields.append(f"{name}: {value}")
        
        return " | ".join(fields)


@dataclass
class ConnectionPolicy:
    """连接池政策配置"""
    # 连接池
    pool_size: int = 10
    max_keepalive_connections: int = 5
    keepalive_expiry: int = 30
    
    # 超时
    connect_timeout: int = 10
    read_timeout: int = 120
    write_timeout: int = 30
    total_timeout: int = 180
    
    # 重试
    retry_enabled: bool = True
    max_retries: int = 3
    retry_interval: float = 1.0
    retry_backoff_factor: float = 2.0
    retry_on_status: List[int] = field(default_factory=lambda: [429, 500, 502, 503, 504])
    
    # SSL
    verify_ssl: bool = True
    ssl_timeout: int = 10
    
    def get_timeout_config(self) -> Dict[str, int]:
        """获取超时配置"""
        return {
            "connect": self.connect_timeout,
            "read": self.read_timeout,
            "write": self.write_timeout,
            "total": self.total_timeout,
        }
    
    def calculate_retry_delay(self, attempt: int) -> float:
        """计算重试延迟（指数退避）"""
        if attempt == 0:
            return 0
        return self.retry_interval * (self.retry_backoff_factor ** (attempt - 1))
    
    def should_retry(self, status_code: int, attempt: int) -> tuple:
        """判断是否应该重试"""
        if not self.retry_enabled:
            return False, "重试已禁用"
        if attempt >= self.max_retries:
            return False, f"已达最大重试次数 ({self.max_retries})"
        if status_code in self.retry_on_status:
            return True, None
        return False, f"状态码 {status_code} 不在重试列表中"


class PolicyManager:
    """政策管理器 - 统一管理三大政策"""
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self._load_policies()
    
    def _load_policies(self):
        """加载政策配置"""
        # 功能政策
        fp = self.config.get('feature_policy', {})
        self.feature = FeaturePolicy(
            sync_call_enabled=fp.get('sync_call_enabled', True),
            async_call_enabled=fp.get('async_call_enabled', True),
            file_upload_enabled=fp.get('file_upload_enabled', True),
            task_query_enabled=fp.get('task_query_enabled', True),
            list_agents_enabled=fp.get('list_agents_enabled', True),
            agent_access_mode=fp.get('agent_access_control', {}).get('mode', 'open'),
            agent_whitelist=fp.get('agent_access_control', {}).get('whitelist', []),
            agent_blacklist=fp.get('agent_access_control', {}).get('blacklist', []),
            max_calls_per_minute=fp.get('rate_limit', {}).get('max_calls_per_minute', 0),
            max_calls_per_day=fp.get('rate_limit', {}).get('max_calls_per_day', 0),
            max_concurrent_tasks=fp.get('rate_limit', {}).get('max_concurrent_tasks', 10),
        )
        
        # 返回结果政策
        rp = self.config.get('result_policy', {})
        self.result = ResultPolicy(
            max_result_length=rp.get('max_result_length', 50000),
            truncate_strategy=rp.get('truncate_strategy', 'truncate'),
            truncate_suffix=rp.get('truncate_suffix', '\n...[结果已截断]'),
            error_include_details=rp.get('error_format', {}).get('include_details', True),
            error_include_stack_trace=rp.get('error_format', {}).get('include_stack_trace', False),
            error_prefix=rp.get('error_format', {}).get('error_prefix', '[错误]'),
            metadata_enabled=rp.get('metadata', {}).get('enabled', True),
            metadata_fields=rp.get('metadata', {}).get('include_fields', [
                "task_id", "agent_id", "agent_name", "elapsed_seconds", 
                "started_at", "completed_at"
            ]),
            add_agent_source=rp.get('success_format', {}).get('add_agent_source', True),
            source_template=rp.get('success_format', {}).get('source_template', "【{agent_name}】\n{result}"),
        )
        
        # 连接池政策
        cp = self.config.get('connection_policy', {})
        self.connection = ConnectionPolicy(
            pool_size=cp.get('pool', {}).get('pool_size', 10),
            max_keepalive_connections=cp.get('pool', {}).get('max_keepalive_connections', 5),
            keepalive_expiry=cp.get('pool', {}).get('keepalive_expiry', 30),
            connect_timeout=cp.get('timeout', {}).get('connect_timeout', 10),
            read_timeout=cp.get('timeout', {}).get('read_timeout', 120),
            write_timeout=cp.get('timeout', {}).get('write_timeout', 30),
            total_timeout=cp.get('timeout', {}).get('total_timeout', 180),
            retry_enabled=cp.get('retry', {}).get('enabled', True),
            max_retries=cp.get('retry', {}).get('max_retries', 3),
            retry_interval=cp.get('retry', {}).get('retry_interval', 1.0),
            retry_backoff_factor=cp.get('retry', {}).get('retry_backoff_factor', 2.0),
            retry_on_status=cp.get('retry', {}).get('retry_on_status', [429, 500, 502, 503, 504]),
            verify_ssl=cp.get('ssl', {}).get('verify_ssl', True),
            ssl_timeout=cp.get('ssl', {}).get('ssl_timeout', 10),
        )
    
    # ==================== 功能政策检查 ====================
    
    def check_sync_call(self) -> tuple:
        """检查同步调用权限"""
        # 1. 检查功能开关
        ok, msg = self.feature.is_feature_enabled("sync_call")
        if not ok:
            return False, msg
        
        # 2. 检查频率限制
        ok, msg = self.feature.check_rate_limit()
        if not ok:
            return False, msg
        
        return True, None
    
    def check_async_call(self, agent_id: str) -> tuple:
        """检查异步调用权限"""
        # 1. 检查功能开关
        ok, msg = self.feature.is_feature_enabled("async_call")
        if not ok:
            return False, msg
        
        # 2. 检查智能体访问权限
        ok, msg = self.feature.check_agent_access(agent_id)
        if not ok:
            return False, msg
        
        # 3. 检查频率限制
        ok, msg = self.feature.check_rate_limit()
        if not ok:
            return False, msg
        
        # 4. 检查并发限制
        ok, msg = self.feature.check_concurrent_limit()
        if not ok:
            return False, msg
        
        return True, None
    
    def check_file_upload(self) -> tuple:
        """检查文件上传权限"""
        return self.feature.is_feature_enabled("file_upload")
    
    def check_task_query(self) -> tuple:
        """检查任务查询权限"""
        return self.feature.is_feature_enabled("task_query")
    
    def check_list_agents(self) -> tuple:
        """检查列出智能体权限"""
        return self.feature.is_feature_enabled("list_agents")
    
    # ==================== 结果处理 ====================
    
    def format_success_result(
        self, 
        result: str, 
        agent_name: str = "", 
        metadata: Dict = None
    ) -> str:
        """格式化成功结果"""
        return self.result.format_result(result, agent_name, metadata)
    
    def format_error_result(self, error_msg: str, details: str = None) -> str:
        """格式化错误结果"""
        return self.result.format_error(error_msg, details)
    
    # ==================== 连接配置 ====================
    
    def get_request_timeout(self) -> int:
        """获取请求超时时间"""
        return self.connection.read_timeout
    
    def should_retry_request(self, status_code: int, attempt: int) -> tuple:
        """判断是否重试请求"""
        return self.connection.should_retry(status_code, attempt)
    
    def get_retry_delay(self, attempt: int) -> float:
        """获取重试延迟"""
        return self.connection.calculate_retry_delay(attempt)


# 装饰器：自动检查功能政策
def require_feature(feature_name: str):
    """装饰器：检查功能是否启用"""
    def decorator(func: Callable):
        @wraps(func)
        def wrapper(self, *args, **kwargs):
            if hasattr(self, 'policy_manager'):
                ok, msg = self.policy_manager.feature.is_feature_enabled(feature_name)
                if not ok:
                    return self.policy_manager.format_error_result(msg)
            return func(self, *args, **kwargs)
        return wrapper
    return decorator


def require_agent_access(arg_name: str = 'agent_id'):
    """装饰器：检查智能体访问权限"""
    def decorator(func: Callable):
        @wraps(func)
        def wrapper(self, *args, **kwargs):
            if hasattr(self, 'policy_manager'):
                agent_id = kwargs.get(arg_name) or (args[0] if args else None)
                if agent_id:
                    ok, msg = self.policy_manager.feature.check_agent_access(agent_id)
                    if not ok:
                        return self.policy_manager.format_error_result(msg)
            return func(self, *args, **kwargs)
        return wrapper
    return decorator
