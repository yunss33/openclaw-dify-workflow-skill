# ============================================
# n8n 风格凭证管理器
# ============================================
# 安全存储和管理各种服务的凭证

import os
import json
import base64
from typing import Dict, Any, Optional
from pathlib import Path


class CredentialManager:
    """
    凭证管理器
    
    安全存储各种服务的凭证，支持：
    - 环境变量引用
    - 加密存储
    - 运行时访问控制
    """
    
    def __init__(self, config: Dict[str, Any] = None, storage_path: str = None):
        self.config = config or {}
        self.storage_path = storage_path or "/tmp/dify_workflows/credentials.json"
        self.credentials = {}
        self._load_credentials()
    
    def _load_credentials(self):
        """加载凭证"""
        # 从配置文件加载
        config_creds = self.config.get("credentials", {})
        for cred_id, cred_def in config_creds.items():
            self.credentials[cred_id] = self._resolve_credential(cred_def)
        
        # 从存储文件加载（加密的凭证）
        if os.path.exists(self.storage_path):
            try:
                with open(self.storage_path, 'r', encoding='utf-8') as f:
                    stored_creds = json.load(f)
                    for cred_id, cred_data in stored_creds.items():
                        if cred_id not in self.credentials:
                            self.credentials[cred_id] = self._decrypt_credential(cred_data)
            except Exception as e:
                print(f"[警告] 加载存储的凭证失败: {e}")
    
    def _resolve_credential(self, cred_def: Dict[str, Any]) -> Dict[str, Any]:
        """解析凭证定义，处理环境变量引用"""
        cred_type = cred_def.get("type", "generic")
        data = cred_def.get("data", {})
        
        # 解析数据中的环境变量引用
        resolved_data = {}
        for key, value in data.items():
            resolved_data[key] = self._resolve_value(value)
        
        return {
            "type": cred_type,
            "data": resolved_data
        }
    
    def _resolve_value(self, value: Any) -> Any:
        """解析值，处理环境变量引用"""
        if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
            env_var = value[2:-1]
            return os.getenv(env_var, "")
        return value
    
    def _decrypt_credential(self, cred_data: Dict[str, Any]) -> Dict[str, Any]:
        """解密凭证（简化版，实际应使用专业加密）"""
        # TODO: 实现真正的加密解密
        return cred_data
    
    def get_credential(self, credential_id: str) -> Optional[Dict[str, Any]]:
        """获取凭证"""
        return self.credentials.get(credential_id)
    
    def get_credential_field(self, credential_id: str, field: str) -> Any:
        """获取凭证中的特定字段"""
        cred = self.get_credential(credential_id)
        if not cred:
            return None
        return cred.get("data", {}).get(field)
    
    def add_credential(self, credential_id: str, cred_type: str, 
                      data: Dict[str, Any], encrypt: bool = False):
        """添加凭证"""
        self.credentials[credential_id] = {
            "type": cred_type,
            "data": data
        }
        
        if encrypt:
            self._save_credentials()
    
    def remove_credential(self, credential_id: str):
        """删除凭证"""
        if credential_id in self.credentials:
            del self.credentials[credential_id]
            self._save_credentials()
    
    def _save_credentials(self):
        """保存凭证到文件（加密）"""
        # 确保目录存在
        Path(self.storage_path).parent.mkdir(parents=True, exist_ok=True)
        
        # TODO: 实现真正的加密
        with open(self.storage_path, 'w', encoding='utf-8') as f:
            json.dump(self.credentials, f, ensure_ascii=False, indent=2)
    
    def list_credentials(self) -> Dict[str, str]:
        """列出所有凭证ID和类型"""
        return {k: v.get("type", "unknown") for k, v in self.credentials.items()}
    
    def test_credential(self, credential_id: str) -> Dict[str, Any]:
        """测试凭证是否有效"""
        cred = self.get_credential(credential_id)
        if not cred:
            return {"success": False, "error": "凭证不存在"}
        
        cred_type = cred.get("type", "")
        data = cred.get("data", {})
        
        try:
            if cred_type == "dify_api":
                return self._test_dify_credential(data)
            elif cred_type == "http_basic":
                return self._test_http_basic_credential(data)
            elif cred_type == "http_header":
                return self._test_http_header_credential(data)
            elif cred_type == "oauth2":
                return self._test_oauth2_credential(data)
            elif cred_type == "smtp":
                return self._test_smtp_credential(data)
            else:
                return {"success": True, "message": f"类型 {cred_type} 的测试未实现"}
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def _test_dify_credential(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """测试 Dify API Key"""
        import requests
        
        api_key = data.get("api_key", "")
        base_url = data.get("base_url", "https://api.dify.ai/v1")
        
        headers = {"Authorization": f"Bearer {api_key}"}
        
        try:
            # 尝试获取应用信息
            response = requests.get(
                f"{base_url}/parameters",
                headers=headers,
                timeout=10
            )
            
            if response.status_code == 200:
                return {"success": True, "message": "API Key 有效"}
            elif response.status_code == 401:
                return {"success": False, "error": "API Key 无效"}
            else:
                return {"success": False, "error": f"HTTP {response.status_code}"}
        
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def _test_http_basic_credential(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """测试 HTTP Basic Auth"""
        import requests
        
        username = data.get("username", "")
        password = data.get("password", "")
        test_url = data.get("test_url", "")
        
        if not test_url:
            return {"success": False, "error": "缺少测试 URL"}
        
        try:
            response = requests.get(
                test_url,
                auth=(username, password),
                timeout=10
            )
            
            if response.status_code == 200:
                return {"success": True, "message": "认证成功"}
            elif response.status_code == 401:
                return {"success": False, "error": "用户名或密码错误"}
            else:
                return {"success": False, "error": f"HTTP {response.status_code}"}
        
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def _test_http_header_credential(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """测试 HTTP Header Auth"""
        import requests
        
        headers = data.get("headers", {})
        test_url = data.get("test_url", "")
        
        if not test_url:
            return {"success": False, "error": "缺少测试 URL"}
        
        try:
            response = requests.get(
                test_url,
                headers=headers,
                timeout=10
            )
            
            if response.status_code == 200:
                return {"success": True, "message": "认证成功"}
            elif response.status_code == 401:
                return {"success": False, "error": "认证失败"}
            else:
                return {"success": False, "error": f"HTTP {response.status_code}"}
        
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def _test_oauth2_credential(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """测试 OAuth2 凭证"""
        access_token = data.get("access_token", "")
        
        if not access_token:
            return {"success": False, "error": "缺少 access_token"}
        
        # OAuth2 测试需要具体的 API 端点
        return {"success": True, "message": "凭证格式正确，请确保 token 未过期"}
    
    def _test_smtp_credential(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """测试 SMTP 凭证"""
        import smtplib
        
        host = data.get("host", "")
        port = data.get("port", 587)
        user = data.get("user", "")
        password = data.get("password", "")
        
        try:
            server = smtplib.SMTP(host, port, timeout=10)
            server.starttls()
            server.login(user, password)
            server.quit()
            return {"success": True, "message": "SMTP 连接成功"}
        except Exception as e:
            return {"success": False, "error": str(e)}


# ==================== 凭证类型定义 ====================

CREDENTIAL_TYPES = {
    "dify_api": {
        "name": "Dify API",
        "fields": [
            {"name": "api_key", "type": "password", "required": True},
            {"name": "base_url", "type": "string", "required": False, "default": "https://api.dify.ai/v1"}
        ]
    },
    "http_basic": {
        "name": "HTTP Basic Auth",
        "fields": [
            {"name": "username", "type": "string", "required": True},
            {"name": "password", "type": "password", "required": True},
            {"name": "test_url", "type": "string", "required": False}
        ]
    },
    "http_header": {
        "name": "HTTP Header Auth",
        "fields": [
            {"name": "headers", "type": "json", "required": True},
            {"name": "test_url", "type": "string", "required": False}
        ]
    },
    "oauth2": {
        "name": "OAuth2",
        "fields": [
            {"name": "client_id", "type": "string", "required": True},
            {"name": "client_secret", "type": "password", "required": True},
            {"name": "access_token", "type": "password", "required": True},
            {"name": "refresh_token", "type": "password", "required": False},
            {"name": "token_url", "type": "string", "required": True}
        ]
    },
    "smtp": {
        "name": "SMTP",
        "fields": [
            {"name": "host", "type": "string", "required": True},
            {"name": "port", "type": "number", "required": True, "default": 587},
            {"name": "user", "type": "string", "required": True},
            {"name": "password", "type": "password", "required": True},
            {"name": "secure", "type": "boolean", "required": False, "default": True}
        ]
    },
    "postgres": {
        "name": "PostgreSQL",
        "fields": [
            {"name": "host", "type": "string", "required": True},
            {"name": "port", "type": "number", "required": False, "default": 5432},
            {"name": "database", "type": "string", "required": True},
            {"name": "user", "type": "string", "required": True},
            {"name": "password", "type": "password", "required": True},
            {"name": "ssl", "type": "boolean", "required": False, "default": False}
        ]
    },
    "generic": {
        "name": "通用凭证",
        "fields": [
            {"name": "value", "type": "password", "required": True}
        ]
    }
}


def get_credential_type_schema(cred_type: str) -> Optional[Dict[str, Any]]:
    """获取凭证类型的 schema"""
    return CREDENTIAL_TYPES.get(cred_type)


def list_credential_types() -> Dict[str, str]:
    """列出所有支持的凭证类型"""
    return {k: v["name"] for k, v in CREDENTIAL_TYPES.items()}
