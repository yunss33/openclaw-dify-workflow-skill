# ============================================
# AI智能体连接器 2.0 - 中台适配器
# ============================================
# 职责：调用 MarketingForce 中台 API
# 不包含任何渠道（飞书/钉钉）逻辑

import os
import json
import time
import threading
import requests
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass
from datetime import datetime, timedelta

# 导入持久化任务管理器
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from utils.task_manager import task_manager
from utils.policy_manager import PolicyManager


@dataclass
class AgentConfig:
    """智能体配置"""
    id: str
    name: str
    description: str
    api_url: str
    agent_code: str
    agent_version: str
    flow_type: str  # chatflow | workflow
    api_key: str
    tags: List[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "api_url": self.api_url,
            "agent_code": self.agent_code,
            "flow_type": self.flow_type,
            "tags": self.tags or []
        }


@dataclass
class SessionInfo:
    """会话信息"""
    session_sn: str
    created_at: datetime
    last_used: datetime


class MidPlatformAdapter:
    """
    MarketingForce 中台适配器
    
    API 端点:
    - 创建会话: GET  /open/v1/session/{agent_code}
    - 运行对话: POST /open/v1/chatFlow/run/{agent_code}
    - 运行工作流: POST /open/v1/workFlow/run/{agent_code}
    - 上传文件: POST /open/v1/file/upload
    """
    
    # 默认会话过期时间（秒）
    DEFAULT_SESSION_TTL = 3600  # 1小时
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        
        # 解析api_key（支持环境变量占位符和 openclaw.json env 回退）
        raw_api_key = config.get('api_key', '')
        if raw_api_key.startswith('${') and raw_api_key.endswith('}'):
            env_name = raw_api_key[2:-1]
            # 优先从系统环境变量获取
            self.api_key = os.environ.get(env_name)
            
            # 如果系统环境变量不存在，尝试从 openclaw.json 的 env 字段获取
            if not self.api_key:
                self.api_key = self._get_env_from_openclaw_json(env_name)
            
            # 如果都没有，使用原始值（可能导致后续报错）
            if not self.api_key:
                self.api_key = raw_api_key
        else:
            self.api_key = raw_api_key
        
        self.timeout = config.get('timeout', 120)
        
        # 初始化政策管理器（三大政策）
        self.policy_manager = PolicyManager(config)
        
        # 加载智能体配置
        self.agents: Dict[str, AgentConfig] = {}
        self._load_agents()
        
        # 当前智能体
        self.current_agent_id = config.get('default_agent', 'news')
        
        # 会话管理（按用户隔离）- 改用带时间戳的结构
        # 结构: {agent_id: {user_id: SessionInfo}}
        self.sessions: Dict[str, Dict[str, SessionInfo]] = {}
        self._session_lock = threading.Lock()
        
        # 会话过期时间
        self.session_ttl = config.get('session_ttl', self.DEFAULT_SESSION_TTL)
        
        # 使用持久化任务管理器（单例）
        self.task_manager = task_manager
        
        # 设置任务过期时间
        task_ttl = config.get('task_ttl')
        if task_ttl:
            self.task_manager.set_ttl(task_ttl)
        
        # ==================== HTTP 连接池 ====================
        # 使用 requests.Session 管理连接池，提高稳定性
        self._http_session: Optional[requests.Session] = None
        self._session_lock_http = threading.Lock()
    
    def _get_env_from_openclaw_json(self, env_name: str) -> Optional[str]:
        """
        从 openclaw.json 的 env 字段获取环境变量值
        作为系统环境变量的回退方案
        """
        try:
            # 尝试多个可能的 openclaw.json 路径
            possible_paths = [
                '/workspace/projects/openclaw.json',
                os.path.expanduser('~/.openclaw/openclaw.json'),
                'openclaw.json'
            ]
            
            for json_path in possible_paths:
                if os.path.exists(json_path):
                    with open(json_path, 'r') as f:
                        data = json.load(f)
                        env_dict = data.get('env', {})
                        value = env_dict.get(env_name)
                        if value:
                            return value
        except Exception:
            pass
        
        return None
    
    def _load_agents(self):
        """加载智能体配置"""
        agents_config = self.config.get('agents', {})
        
        for agent_id, conf in agents_config.items():
            self.agents[agent_id] = AgentConfig(
                id=agent_id,
                name=conf.get('name', agent_id),
                description=conf.get('description', ''),
                api_url=conf.get('api_url', ''),
                agent_code=conf.get('agent_code', ''),
                agent_version=conf.get('agent_version', ''),
                flow_type=conf.get('flow_type', 'chatflow'),
                api_key=conf.get('api_key') or self.api_key,
                tags=conf.get('tags', [])
            )
    
    # ==================== 智能体管理 ====================
    
    def list_agents(self) -> List[Dict[str, Any]]:
        """列出所有智能体"""
        # 政策检查
        ok, msg = self.policy_manager.check_list_agents()
        if not ok:
            return {"error": msg}
        
        # 根据访问控制过滤
        agents = []
        for agent in self.agents.values():
            ok, _ = self.policy_manager.feature.check_agent_access(agent.id)
            if ok:
                agents.append(agent.to_dict())
        
        return agents
    
    def get_agent(self, agent_id: str) -> Optional[AgentConfig]:
        """获取智能体配置"""
        return self.agents.get(agent_id)
    
    def get_current_agent(self) -> Optional[AgentConfig]:
        """获取当前默认智能体"""
        return self.agents.get(self.current_agent_id)
    
    def recommend_agent(self, message: str) -> str:
        """根据消息推荐智能体"""
        message_lower = message.lower()
        
        keywords_map = {
            "news": ["新闻", "通稿", "简报", "报道"],
            "meeting": ["会议", "纪要", "录音"],
            "policy_reader": ["政策", "解读"],
            "work_plan": ["计划", "规划"],
            "work_summary": ["总结", "汇报"],
            "text_polish": ["润色", "优化", "修改"],
            "doc_compliance": ["合规", "审查", "校审"],
        }
        
        for agent_id, keywords in keywords_map.items():
            if agent_id in self.agents:
                for kw in keywords:
                    if kw in message_lower:
                        return agent_id
        
        return self.current_agent_id
    
    # ==================== 核心调用 ====================
    
    def _get_http_session(self) -> requests.Session:
        """
        获取 HTTP Session（不缓存，每次新建）
        
        注意：中台 API 对 Session 缓存敏感，使用裸 requests 更稳定
        """
        # 直接返回新 Session，不做复杂配置
        return requests.Session()
    
    def _http_post(self, url: str, headers: Dict, payload: Dict, timeout: int, verify: bool) -> requests.Response:
        """
        发送 HTTP POST 请求（直接使用 requests，避免 Session 缓存问题）
        
        始终使用 stream=True，这样可以：
        1. 如果中台返回流式，逐步读取避免超时
        2. 如果中台返回非流式，一次性读取
        """
        return requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=timeout,
            verify=verify,
            stream=True  # 始终启用流式读取，避免长任务超时
        )
    
    def _get_headers(self, agent: AgentConfig) -> Dict[str, str]:
        return {
            "Content-Type": "application/json; charset=utf-8",
            "X-API-TOKEN": agent.api_key
        }
    
    def _create_session(self, agent: AgentConfig) -> str:
        """创建会话"""
        url = f"{agent.api_url.rstrip('/')}/open/v1/session/{agent.agent_code}"
        
        try:
            response = requests.get(
                url,
                headers=self._get_headers(agent),
                timeout=10
            )
            result = response.json()
            
            if result.get("code") == 0:
                data_field = result.get("data")
                # data可能是字符串（session_sn）或对象
                if isinstance(data_field, str):
                    return data_field
                else:
                    return result.get("data", {}).get("sessionSn", "")
        except Exception as e:
            print(f"[Adapter] 创建会话失败: {e}")
        
        return ""
    
    def _get_or_create_session(self, agent: AgentConfig, user_id: str = "default") -> str:
        """获取或创建会话（带过期检查）"""
        with self._session_lock:
            # 清理过期会话
            self._cleanup_expired_sessions(agent.id)
            
            if agent.id not in self.sessions:
                self.sessions[agent.id] = {}
            
            # 检查现有会话是否过期
            if user_id in self.sessions[agent.id]:
                session_info = self.sessions[agent.id][user_id]
                
                # 检查是否过期
                if self._is_session_expired(session_info):
                    del self.sessions[agent.id][user_id]
                else:
                    # 更新最后使用时间
                    session_info.last_used = datetime.now()
                    return session_info.session_sn
            
            # 创建新会话
            session_sn = self._create_session(agent)
            if session_sn:
                now = datetime.now()
                self.sessions[agent.id][user_id] = SessionInfo(
                    session_sn=session_sn,
                    created_at=now,
                    last_used=now
                )
            
            return session_sn
    
    def _is_session_expired(self, session_info: SessionInfo) -> bool:
        """检查会话是否过期"""
        elapsed = (datetime.now() - session_info.last_used).total_seconds()
        return elapsed > self.session_ttl
    
    def _cleanup_expired_sessions(self, agent_id: str = None):
        """清理过期会话"""
        now = datetime.now()
        
        if agent_id:
            # 清理指定智能体的过期会话
            if agent_id in self.sessions:
                expired_users = [
                    user_id for user_id, info in self.sessions[agent_id].items()
                    if (now - info.last_used).total_seconds() > self.session_ttl
                ]
                for user_id in expired_users:
                    del self.sessions[agent_id][user_id]
        else:
            # 清理所有过期会话
            for aid in list(self.sessions.keys()):
                expired_users = [
                    user_id for user_id, info in self.sessions[aid].items()
                    if (now - info.last_used).total_seconds() > self.session_ttl
                ]
                for user_id in expired_users:
                    del self.sessions[aid][user_id]
    
    def get_session_stats(self) -> Dict[str, Any]:
        """获取会话统计信息"""
        with self._session_lock:
            total = sum(len(users) for users in self.sessions.values())
            return {
                "total_sessions": total,
                "session_ttl_seconds": self.session_ttl,
                "agents": {
                    agent_id: len(users) 
                    for agent_id, users in self.sessions.items()
                }
            }
    
    def _build_payload(
        self,
        agent: AgentConfig,
        message: str,
        session_sn: str = None,
        files: List[Dict] = None
    ) -> Dict[str, Any]:
        """构建请求体"""
        files = files or []
        
        # 特殊处理：Meeting智能体
        if agent.agent_code == "agent-50c3c8b461ab41d38ba5fbf":
            # Meeting智能体使用workflow格式，参数名为"会议音频"
            user_obj = {}
            
            for f in files:
                user_obj["会议音频"] = {
                    "fileSn": f.get("fileSn"),
                    "fileName": f.get("fileName", "")
                }
            
            return {
                "versionSn": agent.agent_version,
                "stream": False,
                "user": user_obj
            }
        
        if agent.flow_type == "workflow":
            # Workflow 格式
            user_obj = {"input": message} if message else {}
            
            for f in files:
                user_obj[f.get("param_name", "file")] = {
                    "fileSn": f.get("fileSn"),
                    "fileName": f.get("fileName", "")
                }
            
            return {
                "versionSn": agent.agent_version,
                "user": user_obj
            }
        else:
            # ChatFlow 格式
            doc_obj = {}
            if files:
                f = files[0]
                doc_obj = {
                    "fileName": f.get("fileName", ""),
                    "fileSn": f.get("fileSn", "")
                }
            
            return {
                "sessionSn": session_sn or "",
                "versionSn": agent.agent_version,
                "stream": False,
                "user": {
                    "input": message,
                    "doc": doc_obj
                }
            }
    
    def _extract_result(self, response_data: Dict) -> str:
        """
        提取返回结果
        
        支持格式：
        1. 非流式: {"code": 0, "data": {"output": {...}, "status": "SUCCESS"}}
        2. ChatFlow: {"code": 0, "data": {"content": {"output": [...]}}}
        3. Workflow: {"code": 0, "data": {"output": "结果字符串"}}
        """
        # 检查错误
        if response_data.get("code") and response_data.get("code") != 0:
            return f"[错误] {response_data.get('message', '调用失败')}"
        
        data = response_data.get("data", {})
        
        # ==================== 非流式格式（中台文档） ====================
        # data.output 可能是对象或字符串
        if "output" in data:
            output = data.get("output")
            
            # 检查状态
            status = data.get("status", "")
            if status == "FAIL" or data.get("errorMsg"):
                return f"[错误] {data.get('errorMsg', '任务执行失败')}"
            
            # output 是字符串，直接返回
            if isinstance(output, str):
                return output if output else "[错误] 返回结果为空"
            
            # output 是对象，提取有意义的值
            if isinstance(output, dict):
                # 过滤掉系统变量（以 var_ 开头的可能是中间变量）
                # 优先查找有明显语义的 key
                meaningful_keys = ["result", "text", "content", "answer", "output"]
                for key in meaningful_keys:
                    if key in output and output[key]:
                        value = output[key]
                        if isinstance(value, str):
                            return value
                        elif isinstance(value, dict):
                            return self._format_dict_output(value)
                
                # 如果没有明显语义的 key，遍历所有值找最长文本
                best_value = None
                best_length = 0
                for key, value in output.items():
                    if isinstance(value, str) and len(value) > best_length:
                        best_value = value
                        best_length = len(value)
                    elif isinstance(value, dict):
                        formatted = self._format_dict_output(value)
                        if len(formatted) > best_length:
                            best_value = formatted
                            best_length = len(formatted)
                
                if best_value:
                    return best_value
                
                # 最后尝试格式化整个 output
                return self._format_dict_output(output)
        
        # ==================== ChatFlow 格式 ====================
        content = data.get("content", {})
        if isinstance(content, dict):
            outputs = content.get("output", [])
            if outputs:
                # 优先找 name="output" 的输出
                for out in outputs:
                    if out.get("name") == "output" and out.get("currentValue"):
                        return out.get("currentValue", "")
                
                # 如果没有 name="output"，取所有有 currentValue 的输出
                results = []
                for out in outputs:
                    value = out.get("currentValue")
                    if value:
                        name = out.get("name", "")
                        if isinstance(value, str):
                            results.append(f"**{name}**\n{value}")
                        elif isinstance(value, dict):
                            results.append(f"**{name}**\n{self._format_dict_output(value)}")
                
                if results:
                    return "\n\n---\n\n".join(results)
                
                # 兼容旧格式
                return outputs[0].get("value", outputs[0].get("currentValue", ""))
        
        # ==================== 其他格式 ====================
        # 直接返回字符串
        if isinstance(data, str):
            return data
        
        # 返回空
        return "[错误] 返回结果为空"
    
    def _format_dict_output(self, data: Dict, indent: int = 0) -> str:
        """格式化字典输出为可读文本"""
        if not isinstance(data, dict):
            return str(data)
        
        lines = []
        for key, value in data.items():
            # 跳过看起来像系统变量的 key
            if key.startswith("var_") and len(key) > 20:
                continue
            
            prefix = "  " * indent
            if isinstance(value, dict):
                lines.append(f"{prefix}**{key}**:")
                lines.append(self._format_dict_output(value, indent + 1))
            elif isinstance(value, list):
                if value and isinstance(value[0], str):
                    lines.append(f"{prefix}**{key}**: {', '.join(value)}")
                else:
                    lines.append(f"{prefix}**{key}**: {len(value)} 项")
            elif isinstance(value, str):
                # 截断过长的值
                display_value = value[:500] + "..." if len(value) > 500 else value
                lines.append(f"{prefix}**{key}**: {display_value}")
            else:
                lines.append(f"{prefix}**{key}**: {value}")
        
        return "\n".join(lines) if lines else str(data)
    
    def _parse_sse_stream(self, response, on_status_change: callable = None) -> str:
        """
        解析 SSE (Server-Sent Events) 流式响应
        
        中台流式格式：
        data: {"event": "workflow.message", "data": {"name": "变量名", "currentValue": "值"}}
        data: {"event": "node.execution.completed", ...}
        
        结束事件：
        data: {"event": "agent.execution.completed", "data": {"status": "SUCCESS"}}
        """
        result_parts = {}  # {变量名: 值}
        final_result = None
        buffer = ""  # 缓冲区，处理跨行 JSON
        event_count = 0  # 事件计数
        last_notify_time = 0  # 上次通知时间
        
        def notify(stage: str, msg: str):
            if on_status_change:
                try:
                    on_status_change(stage, msg)
                except:
                    pass
        
        try:
            for line in response.iter_lines(decode_unicode=True):
                if not line:
                    continue
                
                # 跳过非 data 行
                if not line.startswith('data:'):
                    continue
                
                # 解析 data 内容
                data_str = line[5:].strip()  # 去掉 "data:" 前缀
                if not data_str:
                    continue
                
                event_count += 1
                
                # 每 10 个事件或每 30 秒通知一次进度
                current_time = time.time()
                if event_count % 10 == 0 or current_time - last_notify_time > 30:
                    notify("streaming", f"已接收 {event_count} 个事件...")
                    last_notify_time = current_time
                
                # 尝试解析 JSON
                try:
                    data = json.loads(data_str)
                except json.JSONDecodeError:
                    # JSON 不完整，累积到缓冲区
                    buffer += data_str
                    # 尝试解析累积的内容
                    try:
                        data = json.loads(buffer)
                        buffer = ""  # 重置缓冲区
                    except json.JSONDecodeError:
                        # 仍然不完整，继续累积
                        continue
                
                event = data.get('event', '')
                
                # 检查是否是结束事件
                if 'completed' in event or 'end' in event or event == 'agent.execution.finished':
                    notify("streaming", f"检测到结束事件: {event}")
                    # 尝试提取最终结果
                    data_field = data.get('data', {})
                    if isinstance(data_field, dict):
                        if data_field.get('status') == 'FAIL':
                            return f"[错误] {data_field.get('errorMsg', '任务执行失败')}"
                        # 提取 output
                        if 'output' in data_field:
                            final_result = data_field['output']
                            if isinstance(final_result, dict):
                                final_result = self._format_dict_output(final_result)
                            notify("streaming", "已提取最终结果")
                            break
                
                # 提取中间结果
                data_field = data.get('data', {})
                if isinstance(data_field, dict):
                    name = data_field.get('name', '')
                    value = data_field.get('currentValue')
                    
                    # 只保存有意义的输出（跳过系统变量）
                    if name and value and not name.startswith('var_'):
                        if isinstance(value, str) and len(value) > 50:  # 只保存较长的文本输出
                            result_parts[name] = value
                        elif isinstance(value, dict):
                            result_parts[name] = self._format_dict_output(value)
                        elif isinstance(value, list) and value:
                            # 数组类型，可能包含文件信息等
                            result_parts[name] = value
            
            # 返回结果
            if final_result:
                return final_result
            
            if result_parts:
                # 返回最长的结果
                best = max(result_parts.values(), key=lambda x: len(x) if isinstance(x, str) else 0)
                if isinstance(best, str):
                    return best
                return str(best)
            
            # 如果没有提取到结果，尝试读取整个响应
            content = response.content.decode('utf-8')
            if content:
                # 尝试解析最后一个完整的 JSON
                last_json_start = content.rfind('data:')
                if last_json_start >= 0:
                    try:
                        last_data = json.loads(content[last_json_start + 5:].strip())
                        if 'data' in last_data:
                            return self._format_dict_output(last_data['data'])
                    except:
                        pass
            
            return "[错误] 流式响应为空"
            
        except Exception as e:
            print(f"[Adapter] 解析流式响应异常: {e}")
            return f"[错误] 流式响应解析失败: {e}"
    
    def chat(
        self,
        message: str,
        agent_id: str = None,
        files: List[Dict] = None,
        inputs: Dict = None,
        timeout: int = None,
        user_id: str = "default",
        on_status_change: callable = None
    ) -> str:
        """
        同步调用智能体
        
        Args:
            message: 消息内容
            agent_id: 智能体ID
            files: 文件列表
            inputs: 额外参数
            timeout: 超时时间
            user_id: 用户ID
            on_status_change: 状态变化回调函数 (stage: str, message: str) -> None
        """
        target_agent_id = agent_id or self.current_agent_id
        
        # 状态回调
        def notify(stage: str, msg: str):
            if on_status_change:
                try:
                    on_status_change(stage, msg)
                except:
                    pass
        
        notify("running", "正在检查权限...")
        
        # ==================== 政策检查 ====================
        # 1. 功能开关检查
        ok, msg = self.policy_manager.check_sync_call()
        if not ok:
            return self.policy_manager.format_error_result(msg)
        
        # 2. 智能体访问权限检查
        ok, msg = self.policy_manager.feature.check_agent_access(target_agent_id)
        if not ok:
            return self.policy_manager.format_error_result(msg)
        
        # 3. 文件上传检查
        if files:
            ok, msg = self.policy_manager.check_file_upload()
            if not ok:
                return self.policy_manager.format_error_result(msg)
        
        # ==================== 执行调用 ====================
        agent = self.agents.get(target_agent_id)
        if not agent:
            return self.policy_manager.format_error_result(f"智能体 {target_agent_id} 不存在")
        
        notify("running", f"准备调用智能体: {agent.name}")
        
        # 获取会话（ChatFlow 需要）
        session_sn = ""
        if agent.flow_type == "chatflow":
            notify("running", "正在创建会话...")
            session_sn = self._get_or_create_session(agent, user_id)

        # 构建请求（注意：flow_type 大小写敏感）
        # 特殊处理：Meeting智能体使用小写的workflow路径
        if agent.agent_code == "agent-50c3c8b461ab41d38ba5fbf":
            url = f"{agent.api_url.rstrip('/')}/open/v1/workflow/run/{agent.agent_code}"
        elif agent.flow_type == "chatflow":
            url = f"{agent.api_url.rstrip('/')}/open/v1/chatFlow/run/{agent.agent_code}"
        else:
            url = f"{agent.api_url.rstrip('/')}/open/v1/workFlow/run/{agent.agent_code}"
        payload = self._build_payload(agent, message, session_sn, files)
        
        notify("running", "正在发送请求到中台...")
        
        # 使用政策中的超时配置
        request_timeout = timeout or self.policy_manager.connection.read_timeout
        
        # 带重试的请求
        result = self._request_with_retry(
            url, agent, payload, request_timeout, notify
        )
        
        # ==================== 结果格式化 ====================
        # 检查 result 类型
        if isinstance(result, str) and result.startswith("[错误]"):
            return result  # 错误结果保持原样
        
        return self.policy_manager.format_success_result(
            result=str(result),
            agent_name=agent.name
        )
    
    def _request_with_retry(
        self,
        url: str,
        agent: AgentConfig,
        payload: Dict,
        timeout: int,
        on_status_change: callable = None
    ) -> str:
        """
        带重试逻辑的请求
        
        自动检测响应类型：
        - Content-Type: text/event-stream → 流式处理
        - Content-Type: application/json → 非流式处理
        """
        max_attempts = self.policy_manager.connection.max_retries + 1
        
        # 状态回调
        def notify(stage: str, msg: str):
            if on_status_change:
                try:
                    on_status_change(stage, msg)
                except:
                    pass
        
        for attempt in range(max_attempts):
            try:
                notify("running", "正在建立连接...")
                
                response = self._http_post(
                    url,
                    headers=self._get_headers(agent),
                    payload=payload,
                    timeout=timeout,
                    verify=self.policy_manager.connection.verify_ssl
                )
                
                # 检查是否需要重试
                if response.status_code in self.policy_manager.connection.retry_on_status:
                    ok, msg = self.policy_manager.should_retry_request(response.status_code, attempt)
                    if ok:
                        delay = self.policy_manager.get_retry_delay(attempt)
                        print(f"[Adapter] 请求失败({response.status_code})，{delay}秒后重试(第{attempt+1}次)")
                        notify("running", f"请求失败，{delay}秒后重试...")
                        time.sleep(delay)
                        continue
                    else:
                        return self.policy_manager.format_error_result(
                            f"请求失败: {response.status_code}",
                            msg
                        )
                
                # 根据 Content-Type 自动判断处理方式
                content_type = response.headers.get("Content-Type", "")
                
                if "text/event-stream" in content_type or "stream" in content_type:
                    # 流式响应
                    print(f"[Adapter] 检测到流式响应 (Content-Type: {content_type})")
                    notify("streaming", "正在接收流式数据...")
                    return self._parse_sse_stream(response, on_status_change=notify)
                else:
                    # 非流式响应
                    notify("streaming", "正在解析响应数据...")
                    content = response.content.decode('utf-8')
                    try:
                        result = json.loads(content)
                        return self._extract_result(result)
                    except json.JSONDecodeError as e:
                        return f"[错误] 响应解析失败: {e}"
                
            except requests.Timeout:
                ok, msg = self.policy_manager.should_retry_request(504, attempt)
                if ok:
                    delay = self.policy_manager.get_retry_delay(attempt)
                    print(f"[Adapter] 请求超时，{delay}秒后重试(第{attempt+1}次)")
                    time.sleep(delay)
                    continue
                return self.policy_manager.format_error_result(f"请求超时（{timeout}秒）")
                
            except requests.ConnectionError as e:
                ok, msg = self.policy_manager.should_retry_request(503, attempt)
                if ok:
                    delay = self.policy_manager.get_retry_delay(attempt)
                    print(f"[Adapter] 连接错误，{delay}秒后重试(第{attempt+1}次)")
                    time.sleep(delay)
                    continue
                return self.policy_manager.format_error_result("连接失败", str(e))
                
            except Exception as e:
                return self.policy_manager.format_error_result(str(e))
        
        return self.policy_manager.format_error_result("请求失败", "已达最大重试次数")
    
    # ==================== 异步调用 ====================
    
    def chat_async(
        self,
        message: str,
        agent_id: str = None,
        files: List[Dict] = None,
        inputs: Dict = None,
        user_id: str = "default",
        # 飞书推送参数（从消息上下文获取）
        user_open_id: str = None,
        chat_id: str = None,
        message_id: str = None,
        # 旧版直通输出配置（兼容）
        direct_config: Dict = None
    ) -> Dict[str, Any]:
        """
        异步调用，立即返回任务信息
        
        任务状态持久化到 /tmp/openclaw/tasks/{task_id}.json
        支持：
        - 跨进程查询（飞书渠道可查询）
        - Gateway 重启后状态保留
        - 异步推送：任务完成后自动发送到飞书
        
        Args:
            message: 用户消息
            agent_id: 智能体ID
            files: 文件列表
            inputs: 额外参数
            user_id: 用户标识
            user_open_id: 飞书用户 open_id（用于推送通知）
            chat_id: 飞书群聊 ID（用于群聊回复）
            message_id: 飞书原消息 ID（用于回复原消息）
            direct_config: 旧版直通输出配置（兼容）
        
        返回格式:
        {
            "success": true/false,
            "task_id": "xxx",
            "message": "任务已提交，完成后将推送通知",
            "error": "错误信息(如果失败)"
        }
        """
        target_agent_id = agent_id or self.current_agent_id
        
        # ==================== 政策检查 ====================
        ok, msg = self.policy_manager.check_async_call(target_agent_id)
        if not ok:
            return {
                "success": False,
                "error": msg
            }
        
        # 检查文件上传权限
        if files:
            ok, msg = self.policy_manager.check_file_upload()
            if not ok:
                return {
                    "success": False,
                    "error": msg
                }
        
        # 检查并发限制
        ok, msg = self.policy_manager.feature.check_concurrent_limit()
        if not ok:
            return {
                "success": False,
                "error": msg
            }
        
        # 注意：并发控制现在由守护进程 (task_daemon.py) 管理
        # 不再需要在 adapter 层管理任务槽位
        
        # 兼容旧版 direct_config
        if direct_config:
            user_open_id = user_open_id or direct_config.get("target")
            message_id = message_id or direct_config.get("reply_to")
        
        # 创建持久化任务（包含飞书推送信息）
        # 注意：files 参数在调用前已上传，这里保存的是 fileSn 信息
        task_id = self.task_manager.create_task(
            task_type="chat",
            params={
                "message": message,
                "agent_id": target_agent_id,
                "user_id": user_id,
                "files": files or []  # 保存文件信息供 worker 使用
            },
            user_open_id=user_open_id,
            chat_id=chat_id,
            message_id=message_id
        )
        
        # 提交异步执行（由守护进程处理）
        self.task_manager.submit(task_id=task_id)
        
        # 返回提示信息
        push_hint = ""
        if user_open_id:
            push_hint = "，完成后将推送通知"
        
        return {
            "success": True,
            "task_id": task_id,
            "message": f"任务已提交{push_hint}，请使用 task_id 查询结果"
        }
    
    def _run_async_task_with_policy(
        self,
        task_id: str,
        message: str,
        agent_id: str,
        files: List[Dict],
        inputs: Dict,
        user_id: str,
        user_open_id: str = None,
        chat_id: str = None,
        message_id: str = None
    ):
        """
        执行异步任务（在后台线程中运行）
        
        流程：
        1. 标记任务开始
        2. 调用中台 API
        3. 如果有 user_open_id，推送结果到飞书
        4. 标记任务完成（包含推送状态）
        """
        # 标记开始
        self.task_manager.start_task(task_id)
        
        # 最外层异常保护，确保任何异常都能触发推送
        try:
            try:
                # 执行实际调用
                result = self.chat(
                    message=message,
                    agent_id=agent_id,
                    files=files,
                    inputs=inputs,
                    user_id=user_id
                )
                
                # 检查是否是错误结果
                is_error = result.startswith("[错误]") or result.startswith("[异常]")
                
                # 如果有 user_open_id，推送结果到飞书
                notify_success = False
                notify_message_id = None
                notify_error = None
                
                if user_open_id:
                    send_result = self._send_notify(
                        result=result,
                        user_open_id=user_open_id,
                        chat_id=chat_id,
                        message_id=message_id,
                        is_error=is_error
                    )
                    notify_success = send_result.get("success", False)
                    notify_message_id = send_result.get("message_id")
                    notify_error = send_result.get("error")
                
                # 标记任务完成（统一使用 complete_with_notify 记录推送状态）
                self.task_manager.complete_with_notify(
                    task_id=task_id,
                    result=result if not is_error else None,
                    notify_success=notify_success,
                    notify_message_id=notify_message_id,
                    notify_error=notify_error
                )
                
                # 如果是错误，额外更新状态和错误信息
                if is_error:
                    self.task_manager.update_task(
                        task_id,
                        status="failed",
                        error=result
                    )
                    
            except Exception as e:
                error_msg = str(e)
                self.task_manager.fail_task(task_id, error_msg)
                
                # 异常时也尝试推送，并记录推送状态
                if user_open_id:
                    try:
                        send_result = self._send_notify(
                            result=f"❌ 任务执行失败：{error_msg}",
                            user_open_id=user_open_id,
                            chat_id=chat_id,
                            message_id=message_id,
                            is_error=True
                        )
                        # 更新推送状态
                        self.task_manager.update_task(task_id, feishu={
                            "user_open_id": user_open_id,
                            "chat_id": chat_id,
                            "message_id": message_id,
                            "notify_sent": send_result.get("success", False),
                            "notify_message_id": send_result.get("message_id"),
                            "notify_error": send_result.get("error")
                        })
                    except Exception as notify_error:
                        # 推送失败，记录错误但不影响任务状态
                        print(f"[异步推送] 推送失败: {str(notify_error)}")
                        
        except Exception as e:
            # 最外层异常捕获，确保任务状态正确
            print(f"[异步任务] 最外层异常捕获: {str(e)}")
            try:
                self.task_manager.fail_task(task_id, f"系统异常: {str(e)}")
            except Exception:
                pass
        finally:
            # 释放任务槽位
            self.policy_manager.feature.release_task_slot()
    
    def _send_notify(
        self,
        result: str,
        user_open_id: str,
        chat_id: str = None,
        message_id: str = None,
        is_error: bool = False
    ) -> Dict[str, Any]:
        """
        发送结果通知到飞书
        
        优先级：
        1. 回复原消息（message_id 存在时）
        2. 发送到群聊（chat_id 存在时）
        3. 发送给用户（user_open_id）
        
        Args:
            result: 结果内容
            user_open_id: 用户 open_id
            chat_id: 群聊 ID
            message_id: 原消息 ID（回复模式）
            is_error: 是否是错误消息
        
        Returns:
            {"success": True/False, "message_id": "xxx", "error": "..."}
        """
        try:
            import sys
            sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            from utils.feishu_sender import get_feishu_sender
            
            sender = get_feishu_sender()
            
            if not sender.config:
                print(f"[异步推送] 飞书配置缺失，无法推送")
                return {"success": False, "error": "飞书配置缺失"}
            
            # 构建通知消息
            if is_error:
                notify_content = f"⚠️ **任务执行失败**\n\n{result}"
            else:
                notify_content = f"✅ **任务执行完成**\n\n{result}"
            
            # 截断过长内容
            max_length = 30000
            if len(notify_content) > max_length:
                notify_content = notify_content[:max_length] + "\n\n... (内容过长，已截断)"
            
            # 1. 优先回复原消息
            if message_id:
                print(f"[异步推送] 回复消息 {message_id[:20]}...")
                send_result = sender.reply_message(message_id, notify_content)
                if send_result.get("success"):
                    print(f"[异步推送] 回复成功")
                    return send_result
                else:
                    print(f"[异步推送] 回复失败: {send_result.get('error')}，尝试其他方式")
            
            # 2. 发送到群聊
            if chat_id:
                print(f"[异步推送] 发送到群聊 {chat_id[:20]}...")
                send_result = sender.send_post(chat_id, notify_content, receive_id_type="chat_id")
                if send_result.get("success"):
                    print(f"[异步推送] 群聊发送成功")
                    return send_result
                else:
                    print(f"[异步推送] 群聊发送失败: {send_result.get('error')}，尝试私聊")
            
            # 3. 发送给用户
            print(f"[异步推送] 发送给用户 {user_open_id[:20]}...")
            send_result = sender.send_post(user_open_id, notify_content)
            
            if send_result.get("success"):
                print(f"[异步推送] 用户发送成功")
            else:
                print(f"[异步推送] 用户发送失败: {send_result.get('error')}")
            
            return send_result
            
        except Exception as e:
            print(f"[异步推送] 异常: {str(e)}")
            return {"success": False, "error": str(e)}
    
    def get_task_status(self, task_id: str) -> Dict[str, Any]:
        """
        查询任务状态（从持久化文件读取）
        
        支持：
        - 跨进程查询
        - Gateway 重启后仍可查询
        """
        # 政策检查
        ok, msg = self.policy_manager.check_task_query()
        if not ok:
            return {
                "success": False,
                "error": msg
            }
        
        status = self.task_manager.get_status(task_id)
        
        # 根据结果政策格式化返回
        if status.get("status") == "completed":
            result = status.get("result", "")
            # 应用结果格式化（但不重复添加来源标识）
            if not result.startswith("【"):
                status["result"] = self.policy_manager.result.format_result(
                    result=result,
                    agent_name=status.get("params", {}).get("agent_id", "")
                )
        
        return status
    
    # ==================== 文件上传 ====================
    
    # 文件类型到扩展名的映射
    FILE_EXTENSIONS = {
        "AUDIO": [".mp3", ".wav", ".aac", ".m4a", ".flac", ".ogg", ".wma"],
        "DOCUMENT": [".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".md"],
        "IMAGE": [".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"],
        "VIDEO": [".mp4", ".mov", ".avi", ".mkv", ".flv", ".wmv"],
    }
    
    # 扩展名到文件类型的映射
    EXTENSION_TO_TYPE = {}
    for ftype, exts in FILE_EXTENSIONS.items():
        for ext in exts:
            EXTENSION_TO_TYPE[ext.lower()] = ftype
    
    # 扩展名到 Content-Type 的映射
    CONTENT_TYPES = {
        # 音频
        ".mp3": "audio/mpeg",
        ".wav": "audio/wav",
        ".aac": "audio/aac",
        ".m4a": "audio/mp4",
        ".flac": "audio/flac",
        ".ogg": "audio/ogg",
        ".wma": "audio/x-ms-wma",
        # 文档
        ".pdf": "application/pdf",
        ".doc": "application/msword",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".xls": "application/vnd.ms-excel",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".ppt": "application/vnd.ms-powerpoint",
        ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        ".txt": "text/plain",
        ".md": "text/markdown",
        # 图片
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".gif": "image/gif",
        ".bmp": "image/bmp",
        ".webp": "image/webp",
        # 视频
        ".mp4": "video/mp4",
        ".mov": "video/quicktime",
        ".avi": "video/x-msvideo",
        ".mkv": "video/x-matroska",
    }
    
    def _detect_file_type(self, file_name: str, file_bytes: bytes = None) -> str:
        """
        检测文件类型
        
        优先级：
        1. 根据文件扩展名判断
        2. 根据文件魔数判断（如果提供了 file_bytes）
        
        Returns:
            文件类型: AUDIO, DOCUMENT, IMAGE, VIDEO
        """
        # 1. 根据扩展名判断
        ext = os.path.splitext(file_name)[1].lower()
        if ext in self.EXTENSION_TO_TYPE:
            return self.EXTENSION_TO_TYPE[ext]
        
        # 2. 根据文件魔数判断
        if file_bytes and len(file_bytes) >= 4:
            header = file_bytes[:16]
            
            # 音频文件魔数
            if header[:3] == b'ID3' or header[:2] == b'\xff\xfb':
                return "AUDIO"  # MP3
            if header[:4] == b'fLaC':
                return "AUDIO"  # FLAC
            if header[:4] == b'OggS':
                return "AUDIO"  # OGG
            if header[:8] == b'\x00\x00\x00\x20\x66\x74\x79\x70':
                return "AUDIO"  # M4A
            
            # 图片文件魔数
            if header[:8] == b'\x89PNG\r\n\x1a\n':
                return "IMAGE"  # PNG
            if header[:2] == b'\xff\xd8':
                return "IMAGE"  # JPEG
            if header[:6] in [b'GIF87a', b'GIF89a']:
                return "IMAGE"  # GIF
            
            # PDF 文件魔数
            if header[:4] == b'%PDF':
                return "DOCUMENT"
            
            # 视频文件魔数
            if header[:4] in [b'\x00\x00\x00\x1c', b'\x00\x00\x00\x20']:
                return "VIDEO"  # MP4
        
        # 默认返回文档类型
        return "DOCUMENT"
    
    def _ensure_file_extension(self, file_name: str, file_type: str) -> str:
        """
        确保文件名有正确的后缀
        
        Args:
            file_name: 原始文件名
            file_type: 文件类型 (AUDIO, DOCUMENT, IMAGE, VIDEO)
        
        Returns:
            带正确后缀的文件名
        """
        # 如果已经有后缀，直接返回
        if '.' in os.path.basename(file_name):
            return file_name
        
        # 根据类型添加默认后缀
        default_extensions = {
            "AUDIO": ".mp3",
            "DOCUMENT": ".pdf",
            "IMAGE": ".jpg",
            "VIDEO": ".mp4"
        }
        
        ext = default_extensions.get(file_type, ".bin")
        return f"{file_name}{ext}"
    
    def upload_file(
        self,
        file_bytes: bytes,
        file_name: str,
        agent_id: str = None,
        file_type: str = None
    ) -> Dict[str, Any]:
        """
        上传文件到中台
        
        Args:
            file_bytes: 文件内容
            file_name: 文件名（会自动处理后缀）
            agent_id: 智能体ID
            file_type: 文件类型 (AUDIO/DOCUMENT/IMAGE/VIDEO)，不传则自动检测
        
        Returns:
            上传结果，包含 fileSn, fileName, type
        
        示例:
            # 音频文件（自动检测）
            result = adapter.upload_file(audio_bytes, "recording.aac")
            # => {"success": True, "fileSn": "xxx", "fileName": "recording.aac", "type": "AUDIO"}
            
            # 无后缀文件（自动添加）
            result = adapter.upload_file(audio_bytes, "recording")
            # => {"success": True, "fileSn": "xxx", "fileName": "recording.mp3", "type": "AUDIO"}
        """
        # 政策检查
        ok, msg = self.policy_manager.check_file_upload()
        if not ok:
            return {"success": False, "error": msg}
        
        target_agent_id = agent_id or self.current_agent_id
        ok, msg = self.policy_manager.feature.check_agent_access(target_agent_id)
        if not ok:
            return {"success": False, "error": msg}
        
        agent = self.agents.get(target_agent_id)
        if not agent:
            return {"success": False, "error": f"智能体 {target_agent_id} 不存在"}
        
        # 自动检测文件类型（如果未指定）
        if not file_type:
            file_type = self._detect_file_type(file_name, file_bytes)
        
        # 确保文件名有正确的后缀
        file_name = self._ensure_file_extension(file_name, file_type)
        
        # 获取扩展名和 Content-Type
        ext = os.path.splitext(file_name)[1].lower()
        content_type = self.CONTENT_TYPES.get(ext, "application/octet-stream")
        
        url = f"{agent.api_url.rstrip('/')}/open/v1/file/upload"
        
        try:
            response = requests.post(
                url,
                headers={"X-API-TOKEN": agent.api_key},
                files={"file": (file_name, file_bytes, content_type)},
                data={
                    "fileType": file_type,
                    "agentSn": agent.agent_code,
                    "versionSn": agent.agent_version
                },
                timeout=60,
                verify=self.policy_manager.connection.verify_ssl
            )
            result = response.json()
            
            if result.get("code") == 0:
                data = result.get("data", {})
                return {
                    "success": True,
                    "fileSn": data.get("fileSn", ""),
                    "fileName": file_name,
                    "type": file_type,
                    "content_type": content_type
                }
            else:
                return {"success": False, "error": result.get("message", "上传失败")}
                
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    # ==================== 智能路由 ====================
    
    def smart_call(
        self,
        message: str,
        agent_id: str = None,
        files: List[Dict] = None,
        inputs: Dict = None,
        user_id: str = "default",
        # 飞书推送参数（如有则强制异步）
        user_open_id: str = None,
        chat_id: str = None,
        message_id: str = None
    ) -> Dict[str, Any]:
        """
        智能路由调用 - 根据配置自动选择同步/异步模式
        
        路由规则：
        1. 如果有飞书推送参数（user_open_id），强制异步
        2. 如果智能体配置 preferred_mode="async"，使用异步
        3. 如果有文件上传（特别是音频），使用异步
        4. 其他情况根据 estimated_time 判断
        
        Args:
            message: 用户消息
            agent_id: 智能体ID
            files: 文件列表
            inputs: 额外参数
            user_id: 用户标识
            user_open_id: 飞书用户 open_id（有值则强制异步）
            chat_id: 飞书群聊 ID
            message_id: 飞书原消息 ID
        
        Returns:
            同步模式: BridgeResult 格式
            异步模式: {"success": true, "task_id": "xxx", ...}
        """
        target_agent_id = agent_id or self.current_agent_id
        agent = self.agents.get(target_agent_id)
        
        if not agent:
            return {
                "success": False,
                "error": f"智能体 {target_agent_id} 不存在"
            }
        
        # 获取智能体的路由配置
        agent_config = self.config.get('agents', {}).get(target_agent_id, {})
        routing_config = agent_config.get('routing', {})
        
        preferred_mode = routing_config.get('preferred_mode', 'auto')
        estimated_time = routing_config.get('estimated_time', 30)
        timeout_threshold = routing_config.get('timeout_threshold', 30)
        
        # 决策：是否使用异步
        use_async = False
        reason = ""
        
        # 规则1：有飞书推送参数，强制异步
        if user_open_id:
            use_async = True
            reason = "有飞书推送参数"
        
        # 规则2：配置明确要求异步
        elif preferred_mode == "async":
            use_async = True
            reason = "智能体配置首选异步"
        
        # 规则3：有文件上传（特别是音频），建议异步
        elif files:
            use_async = True
            reason = "有文件上传"
        
        # 规则4：预估时间超过阈值
        elif estimated_time > timeout_threshold:
            use_async = True
            reason = f"预估时间({estimated_time}s)超过阈值({timeout_threshold}s)"
        
        # 规则5：检查全局配置
        elif self.config.get('default_mode') == 'async':
            use_async = True
            reason = "全局默认异步模式"
        
        # 执行调用
        if use_async:
            print(f"[智能路由] 选择异步模式 - 原因: {reason}")
            return self.chat_async(
                message=message,
                agent_id=target_agent_id,
                files=files,
                inputs=inputs,
                user_id=user_id,
                user_open_id=user_open_id,
                chat_id=chat_id,
                message_id=message_id
            )
        else:
            print(f"[智能路由] 选择同步模式 - 预估时间: {estimated_time}s")
            result = self.chat(
                message=message,
                agent_id=target_agent_id,
                files=files,
                inputs=inputs,
                user_id=user_id
            )
            # 转换为 BridgeResult 格式
            return {
                "success": not result.startswith("[错误]"),
                "result": result,
                "mode": "sync"
            }
