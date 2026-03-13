# ============================================
# Dify 平台适配器
# ============================================
# 支持 Dify 的三种应用类型：
# - chatbot: 对话型应用 (Chat Messages API)
# - workflow: 工作流型应用 (Run Workflow API)
# - agent: Agent 型应用 (Chat Messages API with tools)

import os
import json
import time
import requests
from typing import Dict, Any, List, Optional, Generator
from pathlib import Path


class DifyAdapter:
    """
    Dify 平台适配器
    
    API 文档: https://docs.dify.ai/guides/application-publishing/developing-with-apis
    """
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.base_url = self._get_config('base_url', '').rstrip('/')
        self.api_key = self._get_config('api_key', '')
        self.default_app = self._get_config('default_app', '')
        
        # 连接池配置
        conn_config = config.get('connection', {})
        self.timeout = conn_config.get('timeout', {})
        self.retry_config = conn_config.get('retry', {})
        
        # 会话
        self.session = requests.Session()
        pool_config = conn_config.get('pool', {})
        adapter = requests.adapters.HTTPAdapter(
            pool_connections=pool_config.get('pool_size', 10),
            pool_maxsize=pool_config.get('pool_size', 10),
            max_retries=self._create_retry()
        )
        self.session.mount('http://', adapter)
        self.session.mount('https://', adapter)
    
    def _get_config(self, key: str, default=None):
        """获取配置，优先环境变量"""
        env_map = {
            'base_url': 'DIFY_BASE_URL',
            'api_key': 'DIFY_API_KEY',
            'default_app': 'DIFY_DEFAULT_APP'
        }
        if key in env_map:
            env_val = os.getenv(env_map[key])
            if env_val:
                return env_val
        return self.config.get(key, default)
    
    def _create_retry(self):
        """创建重试策略"""
        if not self.retry_config.get('enabled', True):
            return 0
        from urllib3.util.retry import Retry
        return Retry(
            total=self.retry_config.get('max_retries', 3),
            backoff_factor=self.retry_config.get('backoff_factor', 2),
            status_forcelist=self.retry_config.get('retry_on_status', [429, 500, 502, 503, 504])
        )
    
    def _get_headers(self, app_api_key: str = None) -> Dict[str, str]:
        """获取请求头"""
        key = app_api_key or self.api_key
        return {
            'Authorization': f'Bearer {key}',
            'Content-Type': 'application/json'
        }
    
    def _get_app_config(self, app_id: str) -> Optional[Dict[str, Any]]:
        """获取应用配置"""
        apps = self.config.get('apps', {})
        return apps.get(app_id)
    
    def _make_request(self, method: str, endpoint: str, 
                      app_api_key: str = None, **kwargs) -> Dict[str, Any]:
        """发送 HTTP 请求"""
        url = f"{self.base_url}{endpoint}"
        headers = self._get_headers(app_api_key)
        
        timeout = self.timeout.get('total', 300)
        
        try:
            response = self.session.request(
                method=method,
                url=url,
                headers=headers,
                timeout=timeout,
                **kwargs
            )
            response.raise_for_status()
            return response.json()
        except requests.exceptions.Timeout:
            raise DifyError("请求超时", error_type="timeout")
        except requests.exceptions.RequestException as e:
            raise DifyError(f"请求失败: {str(e)}", error_type="request_error")
    
    # ==================== 工作流 API ====================
    
    def run_workflow(self, 
                     inputs: Dict[str, Any],
                     app_id: str = None,
                     response_mode: str = "blocking",
                     user: str = None) -> Dict[str, Any]:
        """
        运行工作流
        
        Args:
            inputs: 工作流输入参数
            app_id: 应用ID（可选，使用默认）
            response_mode: "blocking" 或 "streaming"
            user: 用户标识
        
        Returns:
            Dify 工作流执行结果
        """
        app_config = self._get_app_config(app_id or self.default_app)
        if not app_config:
            raise DifyError(f"应用不存在: {app_id}", error_type="app_not_found")
        
        # 合并默认输入
        default_inputs = app_config.get('inputs', {})
        merged_inputs = {**default_inputs, **inputs}
        
        # 获取应用专用 API Key
        app_api_key = app_config.get('api_key') or self.api_key
        
        # 构建请求体
        payload = {
            'inputs': merged_inputs,
            'response_mode': response_mode,
            'user': user or f'user_{int(time.time())}'
        }
        
        endpoint = '/workflows/run'
        result = self._make_request(
            'POST', endpoint, app_api_key=app_api_key,
            json=payload
        )
        
        return self._format_workflow_result(result, app_config)
    
    def run_workflow_async(self,
                          inputs: Dict[str, Any],
                          app_id: str = None,
                          user: str = None) -> str:
        """
        异步运行工作流（获取任务ID）
        
        注意：Dify workflow API 的 streaming 模式需要自己处理
        这里模拟异步：先启动，然后轮询状态
        """
        # Dify workflow 没有内置的异步任务ID机制
        # 返回一个本地生成的 task_id，用于后续查询
        task_id = f"dify_{int(time.time() * 1000)}_{app_id or 'default'}"
        
        # 启动后台任务（实际实现需要配合任务队列）
        # 这里返回 task_id，实际结果需要通过其他方式获取
        return task_id
    
    # ==================== Chat API ====================
    
    def chat_message(self,
                    query: str,
                    app_id: str = None,
                    conversation_id: str = None,
                    inputs: Dict[str, Any] = None,
                    response_mode: str = "blocking",
                    user: str = None) -> Dict[str, Any]:
        """
        发送对话消息
        
        Args:
            query: 用户输入
            app_id: 应用ID
            conversation_id: 会话ID（继续对话时使用）
            inputs: 额外输入参数
            response_mode: "blocking" 或 "streaming"
            user: 用户标识
        
        Returns:
            Dify 对话结果
        """
        app_config = self._get_app_config(app_id or self.default_app)
        if not app_config:
            raise DifyError(f"应用不存在: {app_id}", error_type="app_not_found")
        
        app_api_key = app_config.get('api_key') or self.api_key
        
        # 构建请求体
        payload = {
            'inputs': inputs or {},
            'query': query,
            'response_mode': response_mode,
            'conversation_id': conversation_id or '',
            'user': user or f'user_{int(time.time())}'
        }
        
        endpoint = '/chat-messages'
        result = self._make_request(
            'POST', endpoint, app_api_key=app_api_key,
            json=payload
        )
        
        return self._format_chat_result(result, app_config)
    
    def get_conversations(self, 
                         app_id: str = None,
                         user: str = None,
                         last_id: str = None,
                         limit: int = 20) -> List[Dict[str, Any]]:
        """获取会话列表"""
        app_config = self._get_app_config(app_id or self.default_app)
        app_api_key = app_config.get('api_key') if app_config else self.api_key
        
        params = {
            'user': user or 'default',
            'limit': limit
        }
        if last_id:
            params['last_id'] = last_id
        
        endpoint = '/conversations'
        result = self._make_request('GET', endpoint, app_api_key=app_api_key, params=params)
        return result.get('data', [])
    
    def get_chat_history(self,
                        conversation_id: str,
                        app_id: str = None,
                        user: str = None,
                        last_id: str = None,
                        limit: int = 20) -> List[Dict[str, Any]]:
        """获取对话历史"""
        app_config = self._get_app_config(app_id or self.default_app)
        app_api_key = app_config.get('api_key') if app_config else self.api_key
        
        params = {
            'user': user or 'default',
            'limit': limit
        }
        if last_id:
            params['last_id'] = last_id
        
        endpoint = f'/conversations/{conversation_id}/messages'
        result = self._make_request('GET', endpoint, app_api_key=app_api_key, params=params)
        return result.get('data', [])
    
    # ==================== 文件 API ====================
    
    def upload_file(self, 
                   file_path: str,
                   app_id: str = None,
                   user: str = None) -> Dict[str, Any]:
        """
        上传文件
        
        Returns:
            {'id': file_id, 'name': filename, 'size': file_size}
        """
        app_config = self._get_app_config(app_id or self.default_app)
        app_api_key = app_config.get('api_key') if app_config else self.api_key
        
        path = Path(file_path)
        if not path.exists():
            raise DifyError(f"文件不存在: {file_path}", error_type="file_not_found")
        
        with open(file_path, 'rb') as f:
            files = {'file': (path.name, f, self._get_mime_type(path.suffix))}
            data = {'user': user or f'user_{int(time.time())}'}
            
            url = f"{self.base_url}/files/upload"
            headers = {'Authorization': f'Bearer {app_api_key}'}
            
            response = self.session.post(url, headers=headers, files=files, data=data)
            response.raise_for_status()
            result = response.json()
            
            return {
                'id': result.get('id'),
                'name': result.get('name'),
                'size': result.get('size'),
                'type': result.get('mime_type')
            }
    
    def _get_mime_type(self, ext: str) -> str:
        """获取文件 MIME 类型"""
        mime_types = {
            '.txt': 'text/plain',
            '.pdf': 'application/pdf',
            '.doc': 'application/msword',
            '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            '.png': 'image/png',
            '.jpg': 'image/jpeg',
            '.jpeg': 'image/jpeg',
            '.gif': 'image/gif',
            '.mp3': 'audio/mpeg',
            '.mp4': 'video/mp4',
        }
        return mime_types.get(ext.lower(), 'application/octet-stream')
    
    # ==================== 应用管理 ====================
    
    def list_apps(self) -> List[Dict[str, Any]]:
        """列出所有配置的应用/工作流"""
        apps = self.config.get('apps', {})
        result = []
        for app_id, app_config in apps.items():
            result.append({
                'id': app_id,
                'name': app_config.get('name', app_id),
                'description': app_config.get('description', ''),
                'type': app_config.get('type', 'workflow'),
                'tags': app_config.get('tags', []),
                'routing': app_config.get('routing', {})
            })
        return result
    
    def get_app(self, app_id: str) -> Optional[Dict[str, Any]]:
        """获取应用详情"""
        app_config = self._get_app_config(app_id)
        if not app_config:
            return None
        return {
            'id': app_id,
            'name': app_config.get('name', app_id),
            'description': app_config.get('description', ''),
            'type': app_config.get('type', 'workflow'),
            'inputs': app_config.get('inputs', {}),
            'tags': app_config.get('tags', []),
            'routing': app_config.get('routing', {})
        }
    
    def recommend_app(self, message: str) -> str:
        """根据消息推荐应用"""
        apps = self.list_apps()
        if not apps:
            return self.default_app
        
        # 简单的关键词匹配
        msg_lower = message.lower()
        
        # 关键词到标签的映射
        for app in apps:
            tags = [t.lower() for t in app.get('tags', [])]
            for tag in tags:
                if tag in msg_lower:
                    return app['id']
        
        # 返回默认或第一个
        return self.default_app or (apps[0]['id'] if apps else None)
    
    # ==================== 结果格式化 ====================
    
    def _format_workflow_result(self, result: Dict[str, Any], app_config: Dict[str, Any]) -> Dict[str, Any]:
        """格式化工作流结果"""
        return {
            'task_id': result.get('workflow_run_id'),
            'status': 'completed' if result.get('data', {}).get('outputs') else 'failed',
            'outputs': result.get('data', {}).get('outputs', {}),
            'elapsed_seconds': result.get('data', {}).get('elapsed_time', 0),
            'total_tokens': result.get('data', {}).get('total_tokens', 0),
            'created_at': result.get('created_at'),
            'finished_at': result.get('finished_at'),
            'app_id': app_config.get('name'),
            'type': 'workflow'
        }
    
    def _format_chat_result(self, result: Dict[str, Any], app_config: Dict[str, Any]) -> Dict[str, Any]:
        """格式化对话结果"""
        return {
            'message_id': result.get('id'),
            'conversation_id': result.get('conversation_id'),
            'answer': result.get('answer', ''),
            'status': 'completed',
            'total_tokens': result.get('metadata', {}).get('usage', {}).get('total_tokens', 0),
            'created_at': result.get('created_at'),
            'app_id': app_config.get('name'),
            'type': 'chat'
        }


class DifyError(Exception):
    """Dify 错误类"""
    def __init__(self, message: str, error_type: str = "unknown"):
        self.message = message
        self.error_type = error_type
        super().__init__(self.message)
    
    def to_dict(self):
        return {
            'error': self.message,
            'error_type': self.error_type
        }
