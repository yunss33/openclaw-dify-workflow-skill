# ============================================
# Dify + n8n 融合工作流平台 - 核心入口
# ============================================

import os
import yaml
from typing import Dict, Any, List, Optional

__version__ = "4.0.0"


class WorkflowPlatform:
    """
    Dify + n8n 融合工作流平台
    
    核心特性：
    1. Dify LLM 能力 - 工作流/对话/Agent
    2. n8n 触发器 - Webhook/定时/事件/轮询
    3. n8n 节点控制流 - 条件/循环/错误处理/并行
    4. n8n 凭证管理 - 安全存储服务凭证
    5. 多工作流管理 - 可视化节点编排
    """
    
    def __init__(self, config_path: str = None):
        self.config = self._load_config(config_path)
        self._init_components()
    
    def _load_config(self, config_path: str = None) -> Dict[str, Any]:
        """加载配置"""
        config = {}
        
        if config_path is None:
            config_path = os.path.join(
                os.path.dirname(__file__),
                '..',
                'config',
                'config.yaml'
            )
        
        if os.path.exists(config_path):
            try:
                with open(config_path, 'r', encoding='utf-8') as f:
                    full_config = yaml.safe_load(f) or {}
                    config = full_config.get('workflow_platform', {})
            except Exception as e:
                print(f"[警告] 配置文件加载失败: {e}")
        
        # 环境变量覆盖
        env_map = {
            'dify.base_url': 'DIFY_BASE_URL',
            'dify.api_key': 'DIFY_API_KEY',
            'dify.default_app': 'DIFY_DEFAULT_APP',
            'triggers.webhook.secret': 'N8N_WEBHOOK_SECRET'
        }
        
        for config_key, env_var in env_map.items():
            if os.getenv(env_var):
                keys = config_key.split('.')
                target = config
                for key in keys[:-1]:
                    target = target.setdefault(key, {})
                target[keys[-1]] = os.getenv(env_var)
        
        return config
    
    def _init_components(self):
        """初始化组件"""
        # Dify 适配器
        from .adapters.dify import DifyAdapter
        dify_config = self.config.get('dify', {})
        self.dify_adapter = DifyAdapter(dify_config)
        
        # 凭证管理器
        from .engine.credentials import CredentialManager
        cred_config = self.config.get('credentials', {})
        self.credential_manager = CredentialManager(cred_config)
        
        # 工作流引擎
        from .engine.node_engine import WorkflowEngine
        self.workflow_engine = WorkflowEngine(self.dify_adapter, self.credential_manager)
        self.workflow_engine.workflows = self._load_workflows()
        
        # Webhook 服务器
        from .engine.webhook_server import WebhookServer
        webhook_config = self.config.get('triggers', {}).get('webhook', {})
        self.webhook_server = WebhookServer(webhook_config, self.workflow_engine)
        
        # 定时调度器
        from .engine.webhook_server import ScheduleTrigger
        schedule_config = self.config.get('triggers', {}).get('schedule', {})
        self.scheduler = ScheduleTrigger(schedule_config, self.workflow_engine)
    
    def _load_workflows(self) -> Dict[str, Any]:
        """加载工作流定义"""
        return self.config.get('workflows', {})
    
    # ==================== 服务管理 ====================
    
    def start_services(self) -> Dict[str, bool]:
        """启动所有服务"""
        return {
            'webhook': self.webhook_server.start(),
            'scheduler': self.scheduler.start()
        }
    
    def stop_services(self):
        """停止所有服务"""
        self.webhook_server.stop()
        self.scheduler.stop()
    
    def health_check(self) -> Dict[str, Any]:
        """健康检查"""
        return {
            'status': 'healthy',
            'version': __version__,
            'dify_connected': bool(self.config.get('dify', {}).get('base_url')),
            'workflows_count': len(self.workflow_engine.workflows),
            'webhook_running': self.webhook_server.is_running(),
            'credentials_count': len(self.credential_manager.list_credentials())
        }
    
    # ==================== 工作流管理 ====================
    
    def list_workflows(self) -> List[Dict[str, Any]]:
        """列出所有工作流"""
        workflows = []
        for wf_id, wf_def in self.workflow_engine.workflows.items():
            trigger = wf_def.get('trigger', {})
            workflows.append({
                'id': wf_id,
                'name': wf_def.get('name', wf_id),
                'description': wf_def.get('description', ''),
                'trigger_type': trigger.get('type', 'manual'),
                'nodes_count': len(wf_def.get('nodes', [])),
                'enabled': trigger.get('enabled', True)
            })
        return workflows
    
    def get_workflow(self, workflow_id: str) -> Optional[Dict[str, Any]]:
        """获取工作流详情"""
        wf = self.workflow_engine.workflows.get(workflow_id)
        if wf:
            return {'id': workflow_id, **wf}
        return None
    
    def execute_workflow(self, workflow_id: str, 
                        trigger_data: Dict[str, Any] = None,
                        wait_result: bool = True) -> Dict[str, Any]:
        """
        执行工作流
        
        Args:
            workflow_id: 工作流ID
            trigger_data: 触发数据
            wait_result: 是否等待结果
        
        Returns:
            执行结果
        """
        workflow = self.workflow_engine.workflows.get(workflow_id)
        if not workflow:
            return {'error': f'工作流不存在: {workflow_id}'}
        
        trigger_data = trigger_data or {'type': 'manual', 'timestamp': __import__('time').time()}
        
        return self.workflow_engine.execute_workflow(
            workflow=workflow,
            trigger_data=trigger_data,
            env_vars=os.environ
        )
    
    # ==================== Dify 应用管理 ====================
    
    def list_apps(self) -> List[Dict[str, Any]]:
        """列出 Dify 应用（兼容旧接口）"""
        return self.dify_adapter.list_apps()
    
    def run_app(self, app_id: str, inputs: Dict[str, Any] = None, user: str = None) -> Dict[str, Any]:
        """运行 Dify 应用（兼容旧接口）"""
        app_config = self._get_app_config(app_id)
        if not app_config:
            return {'error': f'应用不存在: {app_id}'}
        
        app_type = app_config.get('type', 'workflow')
        
        if app_type == 'workflow':
            return self.dify_adapter.run_workflow(
                inputs=inputs or {},
                app_id=app_id,
                user=user
            )
        else:  # chatbot or agent
            return self.dify_adapter.chat_message(
                query=inputs.get('query', '') if inputs else '',
                app_id=app_id,
                user=user
            )
    
    def _get_app_config(self, app_id: str) -> Optional[Dict[str, Any]]:
        """获取应用配置"""
        apps = self.config.get('apps', {})
        return apps.get(app_id)
    
    # ==================== 凭证管理 ====================
    
    def list_credentials(self) -> Dict[str, str]:
        """列出凭证"""
        return self.credential_manager.list_credentials()
    
    def test_credential(self, credential_id: str) -> Dict[str, Any]:
        """测试凭证"""
        return self.credential_manager.test_credential(credential_id)
    
    def add_credential(self, credential_id: str, cred_type: str, 
                      data: Dict[str, Any], encrypt: bool = False):
        """添加凭证"""
        self.credential_manager.add_credential(credential_id, cred_type, data, encrypt)
    
    # ==================== 触发器管理 ====================
    
    def get_webhook_url(self, workflow_id: str) -> str:
        """获取工作流的 Webhook URL"""
        webhook_config = self.config.get('triggers', {}).get('webhook', {})
        host = webhook_config.get('host', 'localhost')
        port = webhook_config.get('port', 5678)
        prefix = webhook_config.get('path_prefix', '/webhook')
        
        return f"http://{host}:{port}{prefix}/{workflow_id}"
    
    def trigger_webhook(self, workflow_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
        """手动触发 Webhook"""
        trigger_data = {
            'type': 'webhook',
            'method': 'POST',
            'body': data,
            'query': {},
            'headers': {'X-Manual-Trigger': 'true'},
            'workflow_id': workflow_id
        }
        
        return self.execute_workflow(workflow_id, trigger_data)
