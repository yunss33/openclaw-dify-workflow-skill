# ============================================
# n8n 风格 Webhook 服务器
# ============================================
# 接收 HTTP 请求触发工作流执行

import os
import json
import hmac
import hashlib
from typing import Dict, Any, Optional
from http.server import HTTPServer, BaseHTTPRequestHandler
from threading import Thread
import logging

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("webhook_server")


class WebhookHandler(BaseHTTPRequestHandler):
    """Webhook 请求处理器"""
    
    # 类级别的 workflow_engine 和 config
    workflow_engine = None
    config = {}
    
    def log_message(self, format, *args):
        """自定义日志"""
        logger.info(f"{self.address_string()} - {format % args}")
    
    def do_GET(self):
        """处理 GET 请求"""
        self._handle_request("GET")
    
    def do_POST(self):
        """处理 POST 请求"""
        self._handle_request("POST")
    
    def _handle_request(self, method: str):
        """统一请求处理"""
        path = self.path
        
        # 检查路径前缀
        prefix = self.config.get("path_prefix", "/webhook")
        if not path.startswith(prefix):
            self._send_error(404, "Not Found")
            return
        
        # 提取 workflow_id
        workflow_path = path[len(prefix):].strip("/")
        parts = workflow_path.split("/")
        workflow_id = parts[0] if parts else ""
        
        if not workflow_id:
            self._send_error(400, "Missing workflow_id")
            return
        
        # 验证密钥
        if not self._verify_secret():
            self._send_error(401, "Unauthorized")
            return
        
        # 读取请求体
        body = {}
        if method == "POST":
            content_length = int(self.headers.get("Content-Length", 0))
            if content_length > 0:
                body_data = self.rfile.read(content_length)
                try:
                    body = json.loads(body_data.decode("utf-8"))
                except json.JSONDecodeError:
                    body = {"raw": body_data.decode("utf-8")}
        
        # 构建触发数据
        trigger_data = {
            "method": method,
            "path": path,
            "query": self._parse_query(),
            "headers": dict(self.headers),
            "body": body,
            "workflow_id": workflow_id
        }
        
        # 查找并执行工作流
        workflow = self._find_workflow(workflow_id)
        if not workflow:
            self._send_error(404, f"Workflow not found: {workflow_id}")
            return
        
        # 检查工作流触发器类型
        trigger_config = workflow.get("trigger", {})
        trigger_type = trigger_config.get("type", "")
        
        if trigger_type != "webhook":
            self._send_error(400, f"Workflow {workflow_id} is not triggered by webhook")
            return
        
        try:
            # 执行工作流
            result = self.workflow_engine.execute_workflow(
                workflow=workflow,
                trigger_data=trigger_data,
                env_vars=os.environ
            )
            
            # 根据响应模式返回结果
            response_mode = self.config.get("response", {}).get("mode", "immediate")
            
            if response_mode == "immediate":
                # 立即返回，工作流在后台执行
                self._send_json(202, {
                    "message": "Workflow triggered",
                    "workflow_id": workflow_id,
                    "status": "accepted"
                })
            else:
                # 返回工作流执行结果
                self._send_json(200, result)
        
        except Exception as e:
            logger.exception("Workflow execution error")
            self._send_error(500, str(e))
    
    def _verify_secret(self) -> bool:
        """验证 Webhook 密钥"""
        expected_secret = self.config.get("secret", "")
        if not expected_secret:
            return True  # 没有配置密钥则跳过验证
        
        # 从请求头获取密钥
        header_name = self.config.get("secret_header", "X-Webhook-Secret")
        provided_secret = self.headers.get(header_name, "")
        
        # 支持 HMAC 签名验证
        if self.config.get("use_hmac", False):
            signature = self.headers.get("X-Webhook-Signature", "")
            body = self._read_body_for_verification()
            expected_signature = self._compute_hmac(body, expected_secret)
            return hmac.compare_digest(signature, expected_signature)
        
        return provided_secret == expected_secret
    
    def _read_body_for_verification(self) -> bytes:
        """读取请求体用于验证"""
        content_length = int(self.headers.get("Content-Length", 0))
        if content_length > 0:
            return self.rfile.read(content_length)
        return b""
    
    def _compute_hmac(self, body: bytes, secret: str) -> str:
        """计算 HMAC 签名"""
        return hmac.new(
            secret.encode("utf-8"),
            body,
            hashlib.sha256
        ).hexdigest()
    
    def _parse_query(self) -> Dict[str, str]:
        """解析查询参数"""
        from urllib.parse import urlparse, parse_qs
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        return {k: v[0] if v else "" for k, v in params.items()}
    
    def _find_workflow(self, workflow_id: str) -> Optional[Dict[str, Any]]:
        """查找工作流定义"""
        # 从 workflow_engine 获取配置
        if hasattr(self.workflow_engine, 'workflows'):
            return self.workflow_engine.workflows.get(workflow_id)
        return None
    
    def _send_json(self, status_code: int, data: Dict[str, Any]):
        """发送 JSON 响应"""
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        
        # 添加自定义响应头
        custom_headers = self.config.get("response", {}).get("headers", {})
        for key, value in custom_headers.items():
            self.send_header(key, value)
        
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))
    
    def _send_error(self, status_code: int, message: str):
        """发送错误响应"""
        self._send_json(status_code, {"error": message})


class WebhookServer:
    """Webhook 服务器"""
    
    def __init__(self, config: Dict[str, Any], workflow_engine=None):
        self.config = config
        self.workflow_engine = workflow_engine
        self.server = None
        self.thread = None
        self.running = False
    
    def start(self) -> bool:
        """启动 Webhook 服务器"""
        if not self.config.get("enabled", False):
            logger.info("Webhook server is disabled")
            return False
        
        host = self.config.get("host", "0.0.0.0")
        port = self.config.get("port", 5678)
        
        # 设置处理器配置
        WebhookHandler.config = self.config
        WebhookHandler.workflow_engine = self.workflow_engine
        
        try:
            self.server = HTTPServer((host, port), WebhookHandler)
            self.running = True
            
            # 在后台线程运行
            self.thread = Thread(target=self._run_server, daemon=True)
            self.thread.start()
            
            logger.info(f"Webhook server started on http://{host}:{port}")
            return True
        
        except Exception as e:
            logger.error(f"Failed to start webhook server: {e}")
            return False
    
    def _run_server(self):
        """运行服务器循环"""
        while self.running:
            try:
                self.server.handle_request()
            except Exception as e:
                if self.running:
                    logger.error(f"Server error: {e}")
    
    def stop(self):
        """停止 Webhook 服务器"""
        self.running = False
        if self.server:
            self.server.shutdown()
            logger.info("Webhook server stopped")
    
    def is_running(self) -> bool:
        """检查服务器是否运行中"""
        return self.running and self.thread and self.thread.is_alive()


# ==================== 定时任务调度器 ====================

class ScheduleTrigger:
    """定时触发器（基于 Cron）"""
    
    def __init__(self, config: Dict[str, Any], workflow_engine=None):
        self.config = config
        self.workflow_engine = workflow_engine
        self.jobs = []
        self.scheduler = None
    
    def start(self) -> bool:
        """启动定时调度器"""
        if not self.config.get("enabled", False):
            return False
        
        try:
            from apscheduler.schedulers.background import BackgroundScheduler
            from apscheduler.triggers.cron import CronTrigger
            
            self.scheduler = BackgroundScheduler()
            
            # 注册任务
            for job_config in self.config.get("jobs", []):
                if not job_config.get("enabled", True):
                    continue
                
                workflow_id = job_config.get("workflow_id")
                cron_expr = job_config.get("cron")
                timezone = job_config.get("timezone", "UTC")
                
                if not workflow_id or not cron_expr:
                    continue
                
                # 解析 Cron 表达式
                cron_parts = cron_expr.split()
                if len(cron_parts) != 5:
                    logger.warning(f"Invalid cron expression: {cron_expr}")
                    continue
                
                trigger = CronTrigger(
                    minute=cron_parts[0],
                    hour=cron_parts[1],
                    day=cron_parts[2],
                    month=cron_parts[3],
                    day_of_week=cron_parts[4],
                    timezone=timezone
                )
                
                self.scheduler.add_job(
                    self._execute_workflow,
                    trigger=trigger,
                    args=[workflow_id],
                    id=workflow_id,
                    replace_existing=True
                )
                
                logger.info(f"Scheduled job: {workflow_id} ({cron_expr})")
            
            self.scheduler.start()
            return True
        
        except ImportError:
            logger.error("APScheduler not installed. Run: pip install apscheduler")
            return False
        except Exception as e:
            logger.error(f"Failed to start scheduler: {e}")
            return False
    
    def _execute_workflow(self, workflow_id: str):
        """执行定时工作流"""
        workflow = self._find_workflow(workflow_id)
        if not workflow:
            logger.error(f"Workflow not found: {workflow_id}")
            return
        
        trigger_data = {
            "type": "schedule",
            "timestamp": time.time(),
            "workflow_id": workflow_id
        }
        
        try:
            result = self.workflow_engine.execute_workflow(
                workflow=workflow,
                trigger_data=trigger_data,
                env_vars=os.environ
            )
            logger.info(f"Scheduled workflow completed: {workflow_id}")
        except Exception as e:
            logger.error(f"Scheduled workflow failed: {workflow_id}, error: {e}")
    
    def _find_workflow(self, workflow_id: str):
        """查找工作流"""
        if hasattr(self.workflow_engine, 'workflows'):
            return self.workflow_engine.workflows.get(workflow_id)
        return None
    
    def stop(self):
        """停止调度器"""
        if self.scheduler:
            self.scheduler.shutdown()
            logger.info("Scheduler stopped")


import time
