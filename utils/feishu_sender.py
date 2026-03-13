# ============================================
# 飞书消息直发模块
# ============================================
# 职责：直接调用飞书 API 发送消息，不经过 OpenClaw Agent 处理
#
# 使用场景：
# - 中台智能体返回结果后，直接发送到飞书
# - 避免结果被龙虾二次处理

import os
import json
import requests
from requests.adapters import HTTPAdapter
from typing import Dict, Any, Optional, List
from dataclasses import dataclass


@dataclass
class FeishuConfig:
    """飞书配置"""
    app_id: str
    app_secret: str
    tenant_token: str = ""
    
    @classmethod
    def from_env(cls) -> Optional['FeishuConfig']:
        """从环境变量加载配置"""
        app_id = os.getenv('FEISHU_APP_ID') or os.getenv('OPENCLAW_FEISHU_APP_ID')
        app_secret = os.getenv('FEISHU_APP_SECRET') or os.getenv('OPENCLAW_FEISHU_APP_SECRET')
        
        if not app_id or not app_secret:
            return None
        
        return cls(app_id=app_id, app_secret=app_secret)
    
    @classmethod
    def from_openclaw_config(cls) -> Optional['FeishuConfig']:
        """从 OpenClaw 配置文件加载"""
        import yaml
        
        config_path = os.path.join(
            os.getenv('OPENCLAW_STATE_DIR', '/workspace/projects'),
            'openclaw.json'
        )
        
        if not os.path.exists(config_path):
            return None
        
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                config = json.load(f)
            
            env = config.get('env', {})
            app_id = env.get('FEISHU_APP_ID', '')
            app_secret = env.get('FEISHU_APP_SECRET', '')
            
            if not app_id or not app_secret:
                return None
            
            return cls(app_id=app_id, app_secret=app_secret)
        except Exception:
            return None


class FeishuSender:
    """
    飞书消息直发器
    
    直接调用飞书 API 发送消息，绕过 OpenClaw Agent 处理
    
    使用方式：
        sender = FeishuSender()
        
        # 发送文本消息
        sender.send_text("ou_xxx", "你好！")
        
        # 发送富文本消息
        sender.send_post("ou_xxx", "**加粗** 普通文本")
        
        # 发送 Markdown 消息
        sender.send_markdown("ou_xxx", "# 标题\\n内容")
    """
    
    API_BASE = "https://open.feishu.cn/open-apis"
    
    def __init__(self, config: FeishuConfig = None):
        self.config = config or FeishuConfig.from_openclaw_config() or FeishuConfig.from_env()
        self._tenant_token = ""
        self._token_expires = 0
        
        # HTTP 连接池
        self._session: Optional[requests.Session] = None
    
    def _get_session(self) -> requests.Session:
        """获取带连接池的 Session"""
        if self._session is None:
            self._session = requests.Session()
            adapter = HTTPAdapter(
                pool_connections=10,
                pool_maxsize=10,
                max_retries=0
            )
            self._session.mount('http://', adapter)
            self._session.mount('https://', adapter)
            self._session.headers.update({'Connection': 'keep-alive'})
        return self._session
    
    def _get_tenant_token(self) -> str:
        """获取 tenant_access_token"""
        import time
        
        # 检查缓存
        if self._tenant_token and time.time() < self._token_expires:
            return self._tenant_token
        
        if not self.config:
            raise ValueError("飞书配置缺失，请设置 FEISHU_APP_ID 和 FEISHU_APP_SECRET")
        
        url = f"{self.API_BASE}/auth/v3/tenant_access_token/internal"
        
        response = self._get_session().post(
            url,
            json={
                "app_id": self.config.app_id,
                "app_secret": self.config.app_secret
            },
            timeout=10
        )
        
        result = response.json()
        
        if result.get("code") != 0:
            raise ValueError(f"获取 tenant_access_token 失败: {result.get('msg')}")
        
        self._tenant_token = result.get("tenant_access_token", "")
        # 提前 5 分钟过期
        self._token_expires = time.time() + result.get("expire", 7200) - 300
        
        return self._tenant_token
    
    def _get_headers(self) -> Dict[str, str]:
        """获取请求头"""
        return {
            "Authorization": f"Bearer {self._get_tenant_token()}",
            "Content-Type": "application/json; charset=utf-8"
        }
    
    def _normalize_target(self, target: str) -> tuple:
        """
        规范化目标地址
        
        支持格式：
        - "ou_xxx" → open_id
        - "oc_xxx" → chat_id
        - "email@example.com" → email
        - "user:ou_xxx" → open_id
        - "chat:oc_xxx" → chat_id
        """
        target = target.strip()
        
        if target.startswith("user:"):
            return target[5:], "open_id"
        elif target.startswith("chat:"):
            return target[5:], "chat_id"
        elif target.startswith("ou_"):
            return target, "open_id"
        elif target.startswith("oc_"):
            return target, "chat_id"
        elif "@" in target:
            return target, "email"
        else:
            # 默认当作 open_id
            return target, "open_id"
    
    def send_text(
        self,
        target: str,
        text: str,
        receive_id_type: str = None
    ) -> Dict[str, Any]:
        """
        发送文本消息
        
        Args:
            target: 目标用户/群（open_id/chat_id/email）
            text: 文本内容
            receive_id_type: 接收者类型（open_id/chat_id/email/user_id/union_id）
        
        Returns:
            {"success": True, "message_id": "om_xxx"} 或 {"success": False, "error": "..."}
        """
        if not self.config:
            return {"success": False, "error": "飞书配置缺失"}
        
        try:
            target_id, id_type = self._normalize_target(target)
            if receive_id_type:
                id_type = receive_id_type
            
            url = f"{self.API_BASE}/im/v1/messages"
            
            response = self._get_session().post(
                url,
                params={"receive_id_type": id_type},
                headers=self._get_headers(),
                json={
                    "receive_id": target_id,
                    "msg_type": "text",
                    "content": json.dumps({"text": text})
                },
                timeout=30
            )
            
            result = response.json()
            
            if result.get("code") != 0:
                return {"success": False, "error": result.get("msg", "发送失败")}
            
            return {
                "success": True,
                "message_id": result.get("data", {}).get("message_id", "")
            }
            
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def send_post(
        self,
        target: str,
        content: str,
        receive_id_type: str = None
    ) -> Dict[str, Any]:
        """
        发送富文本消息（支持 Markdown）
        
        Args:
            target: 目标用户/群
            content: 富文本内容（Markdown 格式）
            receive_id_type: 接收者类型
        
        Returns:
            {"success": True, "message_id": "om_xxx"} 或 {"success": False, "error": "..."}
        """
        if not self.config:
            return {"success": False, "error": "飞书配置缺失"}
        
        try:
            target_id, id_type = self._normalize_target(target)
            if receive_id_type:
                id_type = receive_id_type
            
            url = f"{self.API_BASE}/im/v1/messages"
            
            # 构建飞书富文本格式
            post_content = {
                "zh_cn": {
                    "content": [[{"tag": "md", "text": content}]]
                }
            }
            
            response = self._get_session().post(
                url,
                params={"receive_id_type": id_type},
                headers=self._get_headers(),
                json={
                    "receive_id": target_id,
                    "msg_type": "post",
                    "content": json.dumps(post_content)
                },
                timeout=30
            )
            
            result = response.json()
            
            if result.get("code") != 0:
                return {"success": False, "error": result.get("msg", "发送失败")}
            
            return {
                "success": True,
                "message_id": result.get("data", {}).get("message_id", "")
            }
            
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def send_markdown(
        self,
        target: str,
        content: str,
        title: str = None,
        receive_id_type: str = None
    ) -> Dict[str, Any]:
        """
        发送 Markdown 消息（使用富文本格式）
        
        飞书不支持原生 Markdown 消息类型，使用富文本 post 类型
        """
        full_content = f"**{title}**\n\n{content}" if title else content
        return self.send_post(target, full_content, receive_id_type)
    
    def send_card(
        self,
        target: str,
        card: Dict[str, Any],
        receive_id_type: str = None
    ) -> Dict[str, Any]:
        """
        发送卡片消息
        
        Args:
            target: 目标用户/群
            card: 卡片内容（字典格式）
            receive_id_type: 接收者类型
        
        Returns:
            {"success": True, "message_id": "om_xxx"} 或 {"success": False, "error": "..."}
        """
        if not self.config:
            return {"success": False, "error": "飞书配置缺失"}
        
        try:
            target_id, id_type = self._normalize_target(target)
            if receive_id_type:
                id_type = receive_id_type
            
            url = f"{self.API_BASE}/im/v1/messages"
            
            response = self._get_session().post(
                url,
                params={"receive_id_type": id_type},
                headers=self._get_headers(),
                json={
                    "receive_id": target_id,
                    "msg_type": "interactive",
                    "content": json.dumps(card)
                },
                timeout=30
            )
            
            result = response.json()
            
            if result.get("code") != 0:
                return {"success": False, "error": result.get("msg", "发送失败")}
            
            return {
                "success": True,
                "message_id": result.get("data", {}).get("message_id", "")
            }
            
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def reply_message(
        self,
        message_id: str,
        text: str,
        reply_in_thread: bool = False
    ) -> Dict[str, Any]:
        """
        回复消息
        
        Args:
            message_id: 要回复的消息ID
            text: 回复内容
            reply_in_thread: 是否回复到话题帖
        
        Returns:
            {"success": True, "message_id": "om_xxx"} 或 {"success": False, "error": "..."}
        """
        if not self.config:
            return {"success": False, "error": "飞书配置缺失"}
        
        try:
            # 规范化 message_id（处理合成的 ID）
            if ':' in message_id:
                message_id = message_id.split(':')[0]
            
            url = f"{self.API_BASE}/im/v1/messages/{message_id}/reply"
            
            post_content = {
                "zh_cn": {
                    "content": [[{"tag": "md", "text": text}]]
                }
            }
            
            response = self._get_session().post(
                url,
                headers=self._get_headers(),
                json={
                    "content": json.dumps(post_content),
                    "msg_type": "post",
                    "reply_in_thread": reply_in_thread
                },
                timeout=30
            )
            
            result = response.json()
            
            if result.get("code") != 0:
                return {"success": False, "error": result.get("msg", "发送失败")}
            
            return {
                "success": True,
                "message_id": result.get("data", {}).get("message_id", "")
            }
            
        except Exception as e:
            return {"success": False, "error": str(e)}


# 单例实例
_sender_instance: Optional[FeishuSender] = None


def get_feishu_sender() -> FeishuSender:
    """获取飞书发送器单例"""
    global _sender_instance
    if _sender_instance is None:
        _sender_instance = FeishuSender()
    return _sender_instance


def send_to_feishu(
    target: str,
    content: str,
    content_type: str = "markdown",
    title: str = None
) -> Dict[str, Any]:
    """
    快捷发送消息到飞书
    
    Args:
        target: 目标用户/群（open_id/chat_id）
        content: 内容
        content_type: 内容类型（text/post/markdown）
        title: 标题（仅 markdown 时有效）
    
    Returns:
        {"success": True/False, "message_id": "...", "error": "..."}
    """
    sender = get_feishu_sender()
    
    if content_type == "text":
        return sender.send_text(target, content)
    elif content_type == "post":
        return sender.send_post(target, content)
    else:  # markdown
        return sender.send_markdown(target, content, title)
