# ============================================
# AI智能体 - 智能路由器
# ============================================
# 功能：根据调用时间自动选择同步或异步策略
# 策略：
#   1. 首次调用 → 异步（安全）
#   2. 有历史记录 → 根据平均时间决策
#   3. 可配置 → 每个智能体可覆盖默认策略
# ============================================

import json
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from enum import Enum


class CallMode(Enum):
    """调用模式"""
    SYNC = "sync"      # 同步调用：等待结果返回
    ASYNC = "async"    # 异步调用：立即返回task_id，后台执行
    AUTO = "auto"      # 自动选择：根据历史记录和配置决策


class RouterDecision(Enum):
    """路由决策"""
    SYNC = "sync"                # 使用同步调用
    ASYNC = "async"              # 使用异步调用
    SYNC_WITH_TIMEOUT = "sync_timeout"  # 同步但设置较长超时


@dataclass
class CallHistory:
    """调用历史记录"""
    agent_id: str
    total_calls: int = 0
    total_time: float = 0.0  # 总耗时（秒）
    success_count: int = 0
    last_call_time: Optional[datetime] = None
    last_success_time: Optional[datetime] = None
    time_samples: List[float] = field(default_factory=list)  # 最近N次调用时间

    @property
    def average_time(self) -> float:
        """平均响应时间"""
        if self.total_calls == 0:
            return 0.0
        return self.total_time / self.total_calls

    @property
    def success_rate(self) -> float:
        """成功率"""
        if self.total_calls == 0:
            return 0.0
        return self.success_count / self.total_calls

    @property
    def median_time(self) -> float:
        """中位数响应时间（更稳定）"""
        if not self.time_samples:
            return 0.0
        sorted_times = sorted(self.time_samples)
        n = len(sorted_times)
        if n % 2 == 0:
            return (sorted_times[n//2 - 1] + sorted_times[n//2]) / 2
        else:
            return sorted_times[n//2]

    def record_call(self, elapsed_time: float, success: bool):
        """记录一次调用"""
        self.total_calls += 1
        self.total_time += elapsed_time
        self.last_call_time = datetime.now()

        if success:
            self.success_count += 1
            self.last_success_time = datetime.now()

        # 保留最近20次调用时间样本
        self.time_samples.append(elapsed_time)
        if len(self.time_samples) > 20:
            self.time_samples.pop(0)

    def to_dict(self) -> Dict:
        """转换为字典"""
        return {
            "agent_id": self.agent_id,
            "total_calls": self.total_calls,
            "average_time": round(self.average_time, 2),
            "median_time": round(self.median_time, 2),
            "success_rate": round(self.success_rate * 100, 2),
            "last_call_time": self.last_call_time.isoformat() if self.last_call_time else None,
            "last_success_time": self.last_success_time.isoformat() if self.last_success_time else None,
            "time_samples": self.time_samples
        }


@dataclass
class AgentRoutingConfig:
    """智能体路由配置"""
    agent_id: str
    preferred_mode: CallMode = CallMode.AUTO  # 首选模式
    estimated_time: int = 30  # 预估响应时间（秒）
    timeout_threshold: int = 30  # 超时阈值（秒）
    force_async_first_call: bool = True  # 首次调用强制异步
    min_samples: int = 3  # 最少样本数才开始基于历史决策
    history_based: bool = True  # 是否基于历史记录决策


class SmartRouter:
    """智能路由器"""

    def __init__(self, history_file: str = "data/call_history.json"):
        self.history_file = Path(history_file)
        self.history: Dict[str, CallHistory] = {}
        self.agent_configs: Dict[str, AgentRoutingConfig] = {}

        # 确保数据目录存在
        self.history_file.parent.mkdir(parents=True, exist_ok=True)

        # 加载历史记录
        self._load_history()

        # 默认路由策略
        self.default_sync_threshold = 30  # 默认30秒阈值
        self.default_timeout = 60  # 默认超时60秒

    # ==================== 配置管理 ====================

    def add_agent_config(self, config: AgentRoutingConfig):
        """添加智能体路由配置"""
        self.agent_configs[config.agent_id] = config

    def get_agent_config(self, agent_id: str) -> AgentRoutingConfig:
        """获取智能体路由配置"""
        return self.agent_configs.get(
            agent_id,
            AgentRoutingConfig(agent_id=agent_id)
        )

    # ==================== 路由决策核心 ====================

    def decide(
        self,
        agent_id: str,
        force_mode: Optional[CallMode] = None
    ) -> Tuple[RouterDecision, int, str]:
        """
        决定使用哪种调用模式

        Returns:
            (decision, timeout, reason)
        """
        # 如果强制指定模式
        if force_mode:
            if force_mode == CallMode.SYNC:
                config = self.get_agent_config(agent_id)
                return (
                    RouterDecision.SYNC,
                    config.estimated_time * 2,
                    "用户指定同步模式"
                )
            else:
                return (
                    RouterDecision.ASYNC,
                    0,
                    "用户指定异步模式"
                )

        # 获取智能体历史记录
        history = self.history.get(agent_id)
        config = self.get_agent_config(agent_id)

        # ==================== 情况1: 首次调用 ====================
        if history is None or history.total_calls == 0:
            if config.force_async_first_call:
                return (
                    RouterDecision.ASYNC,
                    0,
                    f"首次调用，使用异步模式（安全策略）"
                )
            else:
                # 如果不强制异步，使用预估超时时间
                timeout = max(config.estimated_time * 2, 30)
                return (
                    RouterDecision.SYNC_WITH_TIMEOUT,
                    timeout,
                    f"首次调用，同步模式，超时{timeout}秒"
                )

        # ==================== 情况2: 基于历史记录决策 ====================
        if config.history_based and history.total_calls >= config.min_samples:
            avg_time = history.median_time  # 使用中位数更稳定

            if avg_time < config.timeout_threshold:
                # 平均响应时间短 → 同步
                return (
                    RouterDecision.SYNC,
                    int(avg_time * 1.5),  # 1.5倍安全裕度
                    f"基于历史（{history.total_calls}次调用，平均{avg_time:.1f}秒），使用同步模式"
                )
            else:
                # 平均响应时间长 → 异步
                return (
                    RouterDecision.ASYNC,
                    0,
                    f"基于历史（{history.total_calls}次调用，平均{avg_time:.1f}秒），使用异步模式"
                )

        # ==================== 情况3: 数据不足，使用配置 ====================
        if config.preferred_mode == CallMode.SYNC:
            timeout = max(config.estimated_time * 2, self.default_timeout)
            return (
                RouterDecision.SYNC_WITH_TIMEOUT,
                timeout,
                f"使用配置的同步模式，超时{timeout}秒"
            )
        else:
            return (
                RouterDecision.ASYNC,
                0,
                f"使用配置的异步模式"
            )

    # ==================== 历史记录管理 ====================

    def record_call(
        self,
        agent_id: str,
        elapsed_time: float,
        success: bool
    ):
        """记录一次调用"""
        if agent_id not in self.history:
            self.history[agent_id] = CallHistory(agent_id=agent_id)

        self.history[agent_id].record_call(elapsed_time, success)
        self._save_history()

    def get_history(self, agent_id: str) -> Optional[Dict]:
        """获取智能体历史记录"""
        if agent_id not in self.history:
            return None
        return self.history[agent_id].to_dict()

    def get_all_history(self) -> Dict[str, Dict]:
        """获取所有智能体历史记录"""
        return {
            agent_id: history.to_dict()
            for agent_id, history in self.history.items()
        }

    # ==================== 统计信息 ====================

    def get_stats(self) -> Dict:
        """获取路由器统计信息"""
        stats = {
            "total_agents": len(self.history),
            "total_calls": sum(h.total_calls for h in self.history.values()),
            "avg_success_rate": 0.0,
            "agents": {}
        }

        if self.history:
            success_rates = [h.success_rate for h in self.history.values()]
            stats["avg_success_rate"] = sum(success_rates) / len(success_rates)

        for agent_id, history in self.history.items():
            stats["agents"][agent_id] = {
                "total_calls": history.total_calls,
                "average_time": round(history.average_time, 2),
                "median_time": round(history.median_time, 2),
                "success_rate": round(history.success_rate * 100, 2)
            }

        return stats

    # ==================== 持久化 ====================

    def _load_history(self):
        """加载历史记录"""
        if not self.history_file.exists():
            return

        try:
            with open(self.history_file, 'r', encoding='utf-8') as f:
                data = json.load(f)

            for agent_id, data_dict in data.items():
                history = CallHistory(agent_id=agent_id)
                history.total_calls = data_dict.get("total_calls", 0)
                history.total_time = data_dict.get("total_time", 0.0)
                history.success_count = data_dict.get("success_count", 0)

                # 解析时间
                last_call = data_dict.get("last_call_time")
                if last_call:
                    history.last_call_time = datetime.fromisoformat(last_call)

                last_success = data_dict.get("last_success_time")
                if last_success:
                    history.last_success_time = datetime.fromisoformat(last_success)

                history.time_samples = data_dict.get("time_samples", [])

                self.history[agent_id] = history

        except Exception as e:
            print(f"[SmartRouter] 加载历史记录失败: {e}")

    def _save_history(self):
        """保存历史记录"""
        try:
            data = {
                agent_id: history.to_dict()
                for agent_id, history in self.history.items()
            }

            with open(self.history_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)

        except Exception as e:
            print(f"[SmartRouter] 保存历史记录失败: {e}")

    # ==================== 清理 ====================

    def cleanup_old_history(self, days: int = 30):
        """清理旧的历史记录"""
        cutoff_time = datetime.now() - timedelta(days=days)

        for agent_id in list(self.history.keys()):
            history = self.history[agent_id]

            # 如果最后一次调用超过30天，删除
            if history.last_call_time and history.last_call_time < cutoff_time:
                del self.history[agent_id]

        self._save_history()
