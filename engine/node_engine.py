# ============================================
# n8n 风格节点执行引擎
# ============================================
# 支持节点级控制流：条件分支、循环、错误处理、并行执行

import os
import re
import json
import time
from typing import Dict, Any, List, Optional, Callable
from enum import Enum


class NodeType(Enum):
    """节点类型"""
    DIFY_WORKFLOW = "dify_workflow"
    DIFY_CHAT = "dify_chat"
    CONDITION = "condition"
    LOOP = "loop"
    HTTP_REQUEST = "http_request"
    SMTP = "smtp"
    WAIT = "wait"
    CODE = "code"


class ErrorStrategy(Enum):
    """错误处理策略"""
    STOP = "stop"
    CONTINUE = "continue"
    RETRY = "retry"
    FALLBACK = "fallback"


class WorkflowContext:
    """工作流执行上下文"""
    def __init__(self, trigger_data: Dict[str, Any], env_vars: Dict[str, str] = None):
        self.trigger_data = trigger_data
        self.env_vars = env_vars or {}
        self.node_outputs = {}  # 节点输出缓存
        self.variables = {}     # 用户定义的变量
        self.execution_path = []  # 执行路径记录
        self.errors = []        # 错误记录
    
    def get_var(self, path: str) -> Any:
        """获取变量值，支持表达式如 {{$trigger.body.name}}"""
        if not path.startswith("{{") or not path.endswith("}}"):
            return path
        
        expr = path[2:-2].strip()
        
        # $trigger.xxx - 触发器数据
        if expr.startswith("$trigger."):
            keys = expr[9:].split(".")
            value = self.trigger_data
            for key in keys:
                if isinstance(value, dict):
                    value = value.get(key, "")
                else:
                    return ""
            return value
        
        # $env.XXX - 环境变量
        if expr.startswith("$env."):
            return self.env_vars.get(expr[5:], "")
        
        # node_id.outputs.xxx - 节点输出
        if ".outputs." in expr:
            parts = expr.split(".outputs.")
            node_id = parts[0]
            output_key = parts[1]
            node_output = self.node_outputs.get(node_id, {})
            return node_output.get(output_key, "")
        
        # 直接变量名
        return self.variables.get(expr, "")
    
    def resolve_template(self, template: Any) -> Any:
        """解析模板中的所有变量引用"""
        if isinstance(template, str):
            # 检查是否是纯变量引用
            if template.startswith("{{") and template.endswith("}}"):
                return self.get_var(template)
            
            # 替换字符串中的变量引用
            def replace_var(match):
                var_path = match.group(0)
                return str(self.get_var(var_path))
            
            return re.sub(r'\{\{[^}]+\}\}', replace_var, template)
        
        elif isinstance(template, dict):
            return {k: self.resolve_template(v) for k, v in template.items()}
        
        elif isinstance(template, list):
            return [self.resolve_template(item) for item in template]
        
        return template
    
    def set_node_output(self, node_id: str, output: Dict[str, Any]):
        """设置节点输出"""
        self.node_outputs[node_id] = output
    
    def record_execution(self, node_id: str, status: str, error: str = None):
        """记录节点执行"""
        self.execution_path.append({
            "node_id": node_id,
            "status": status,
            "timestamp": time.time(),
            "error": error
        })


class ConditionEvaluator:
    """条件评估器"""
    
    OPERATORS = {
        "eq": lambda a, b: a == b,
        "ne": lambda a, b: a != b,
        "gt": lambda a, b: float(a) > float(b),
        "lt": lambda a, b: float(a) < float(b),
        "gte": lambda a, b: float(a) >= float(b),
        "lte": lambda a, b: float(a) <= float(b),
        "contains": lambda a, b: b in a if a else False,
        "starts_with": lambda a, b: str(a).startswith(str(b)),
        "ends_with": lambda a, b: str(a).endswith(str(b)),
        "regex": lambda a, b: bool(re.search(b, str(a))),
        "exists": lambda a, b: a is not None and a != "",
        "empty": lambda a, b: not a,
    }
    
    @classmethod
    def evaluate(cls, condition: Dict[str, Any], context: WorkflowContext) -> bool:
        """评估单个条件"""
        left = context.resolve_template(condition.get("left", ""))
        operator = condition.get("operator", "eq")
        right = context.resolve_template(condition.get("right", ""))
        
        op_func = cls.OPERATORS.get(operator)
        if not op_func:
            return False
        
        try:
            return op_func(left, right)
        except Exception:
            return False
    
    @classmethod
    def evaluate_group(cls, conditions: List[Dict[str, Any]], 
                       logic: str = "and", 
                       context: WorkflowContext = None) -> bool:
        """评估条件组"""
        if not conditions:
            return True
        
        results = []
        for condition in conditions:
            if "conditions" in condition:  # 嵌套条件组
                result = cls.evaluate_group(
                    condition["conditions"],
                    condition.get("logic", "and"),
                    context
                )
            else:
                result = cls.evaluate(condition, context)
            results.append(result)
        
        if logic == "and":
            return all(results)
        elif logic == "or":
            return any(results)
        elif logic == "not":
            return not any(results)
        
        return False


class NodeExecutor:
    """节点执行器"""
    
    def __init__(self, dify_adapter, credential_manager=None):
        self.dify_adapter = dify_adapter
        self.credential_manager = credential_manager
        self.max_retries = 3
        self.retry_interval = 5
    
    def execute(self, node: Dict[str, Any], context: WorkflowContext) -> Dict[str, Any]:
        """执行单个节点"""
        node_id = node.get("id", "unknown")
        node_type = node.get("type", "")
        
        # 获取错误处理配置
        on_error = node.get("on_error", {})
        error_strategy = on_error.get("strategy", "stop")
        max_retries = on_error.get("max_retries", self.max_retries)
        
        # 执行节点
        retries = 0
        last_error = None
        
        while retries <= max_retries:
            try:
                result = self._execute_node_internal(node, context)
                context.record_execution(node_id, "success")
                return result
            
            except Exception as e:
                last_error = str(e)
                retries += 1
                
                if retries <= max_retries and error_strategy == "retry":
                    time.sleep(on_error.get("retry_interval", self.retry_interval))
                    continue
                
                # 处理错误
                context.record_execution(node_id, "error", last_error)
                
                if error_strategy == "stop":
                    raise
                
                elif error_strategy == "continue":
                    return {"error": last_error, "status": "skipped"}
                
                elif error_strategy == "fallback":
                    fallback_nodes = on_error.get("fallback", [])
                    return self._execute_fallback(fallback_nodes, context)
                
                else:
                    raise
        
        raise Exception(f"节点 {node_id} 执行失败，已重试 {max_retries} 次: {last_error}")
    
    def _execute_node_internal(self, node: Dict[str, Any], context: WorkflowContext) -> Dict[str, Any]:
        """内部节点执行"""
        node_type = node.get("type", "")
        config = node.get("config", {})
        
        # 解析配置中的变量
        resolved_config = context.resolve_template(config)
        
        if node_type == NodeType.DIFY_WORKFLOW.value:
            return self._execute_dify_workflow(resolved_config, context)
        
        elif node_type == NodeType.DIFY_CHAT.value:
            return self._execute_dify_chat(resolved_config, context)
        
        elif node_type == NodeType.CONDITION.value:
            return self._execute_condition(node, context)
        
        elif node_type == NodeType.LOOP.value:
            return self._execute_loop(node, context)
        
        elif node_type == NodeType.HTTP_REQUEST.value:
            return self._execute_http_request(resolved_config, context)
        
        elif node_type == NodeType.WAIT.value:
            return self._execute_wait(resolved_config, context)
        
        elif node_type == NodeType.CODE.value:
            return self._execute_code(resolved_config, context)
        
        else:
            raise Exception(f"未知的节点类型: {node_type}")
    
    def _execute_dify_workflow(self, config: Dict[str, Any], context: WorkflowContext) -> Dict[str, Any]:
        """执行 Dify 工作流节点"""
        app_id = config.get("app_id")
        inputs = config.get("inputs", {})
        user = config.get("user", f"workflow_{int(time.time())}")
        
        result = self.dify_adapter.run_workflow(
            inputs=inputs,
            app_id=app_id,
            user=user
        )
        
        return {
            "outputs": result.get("outputs", {}),
            "status": result.get("status", "unknown"),
            "elapsed_seconds": result.get("elapsed_seconds", 0),
            "total_tokens": result.get("total_tokens", 0)
        }
    
    def _execute_dify_chat(self, config: Dict[str, Any], context: WorkflowContext) -> Dict[str, Any]:
        """执行 Dify 对话节点"""
        app_id = config.get("app_id")
        query = config.get("query", "")
        conversation_id = config.get("conversation_id", "")
        inputs = config.get("inputs", {})
        user = config.get("user", f"workflow_{int(time.time())}")
        
        result = self.dify_adapter.chat_message(
            query=query,
            app_id=app_id,
            conversation_id=conversation_id,
            inputs=inputs,
            user=user
        )
        
        return {
            "answer": result.get("answer", ""),
            "conversation_id": result.get("conversation_id", ""),
            "total_tokens": result.get("total_tokens", 0)
        }
    
    def _execute_condition(self, node: Dict[str, Any], context: WorkflowContext) -> Dict[str, Any]:
        """执行条件节点"""
        conditions = node.get("conditions", [])
        branches = node.get("branches", [])
        
        # 评估每个条件
        condition_results = {}
        for condition in conditions:
            cond_id = condition.get("id", "")
            result = ConditionEvaluator.evaluate_group(
                condition.get("rules", []),
                condition.get("logic", "and"),
                context
            )
            condition_results[cond_id] = result
        
        # 找到匹配的分支
        executed_branch = None
        for branch in branches:
            condition_id = branch.get("condition", "")
            if condition_id == "else":
                if not executed_branch:  # 如果没有其他分支匹配
                    executed_branch = branch
                break
            
            if condition_results.get(condition_id, False):
                executed_branch = branch
                break
        
        # 执行分支中的节点
        if executed_branch:
            branch_nodes = executed_branch.get("nodes", [])
            for branch_node in branch_nodes:
                result = self.execute(branch_node, context)
                context.set_node_output(branch_node.get("id"), result)
        
        return {
            "matched_condition": executed_branch.get("condition") if executed_branch else None,
            "results": condition_results
        }
    
    def _execute_loop(self, node: Dict[str, Any], context: WorkflowContext) -> Dict[str, Any]:
        """执行循环节点"""
        loop_config = node.get("config", {})
        loop_type = loop_config.get("type", "for_each")
        loop_body = node.get("loop_body", [])
        
        results = []
        iteration_count = 0
        max_iterations = loop_config.get("max_iterations", 1000)
        
        if loop_type == "for_each":
            items = loop_config.get("items", [])
            if isinstance(items, str):
                items = context.resolve_template(items)
            if not isinstance(items, list):
                items = [items]
            
            for index, item in enumerate(items):
                if iteration_count >= max_iterations:
                    break
                
                # 设置循环变量
                context.variables["loop_index"] = index
                context.variables["loop_current"] = item
                context.variables["loop_total"] = len(items)
                
                # 执行循环体
                for body_node in loop_body:
                    result = self.execute(body_node, context)
                    context.set_node_output(body_node.get("id"), result)
                
                results.append({"index": index, "item": item})
                iteration_count += 1
        
        elif loop_type == "while":
            condition = loop_config.get("condition", "")
            while iteration_count < max_iterations:
                # 评估条件
                if not ConditionEvaluator.evaluate({"expression": condition}, context):
                    break
                
                context.variables["loop_count"] = iteration_count
                
                for body_node in loop_body:
                    result = self.execute(body_node, context)
                    context.set_node_output(body_node.get("id"), result)
                
                iteration_count += 1
        
        return {
            "count": iteration_count,
            "results": results
        }
    
    def _execute_http_request(self, config: Dict[str, Any], context: WorkflowContext) -> Dict[str, Any]:
        """执行 HTTP 请求节点"""
        import requests
        
        method = config.get("method", "GET").upper()
        url = config.get("url", "")
        headers = config.get("headers", {})
        body = config.get("body", {})
        timeout = config.get("timeout", 30)
        
        response = requests.request(
            method=method,
            url=url,
            headers=headers,
            json=body if method in ["POST", "PUT", "PATCH"] else None,
            timeout=timeout
        )
        
        return {
            "status_code": response.status_code,
            "headers": dict(response.headers),
            "body": response.json() if response.headers.get("content-type", "").startswith("application/json") else response.text
        }
    
    def _execute_wait(self, config: Dict[str, Any], context: WorkflowContext) -> Dict[str, Any]:
        """执行等待节点"""
        wait_time = config.get("seconds", 0)
        max_wait = config.get("max_wait", 86400)
        
        actual_wait = min(wait_time, max_wait)
        time.sleep(actual_wait)
        
        return {
            "waited_seconds": actual_wait
        }
    
    def _execute_code(self, config: Dict[str, Any], context: WorkflowContext) -> Dict[str, Any]:
        """执行代码节点（注意安全风险）"""
        code = config.get("code", "")
        language = config.get("language", "python")
        
        # 创建安全的执行环境
        safe_globals = {
            "context": context,
            "json": json,
            "time": time,
        }
        
        try:
            if language == "python":
                exec(code, safe_globals)
                return safe_globals.get("result", {})
            else:
                return {"error": f"不支持的语言: {language}"}
        except Exception as e:
            return {"error": str(e)}
    
    def _execute_fallback(self, fallback_nodes: List[Dict[str, Any]], 
                         context: WorkflowContext) -> Dict[str, Any]:
        """执行备用节点"""
        results = []
        for node in fallback_nodes:
            result = self.execute(node, context)
            results.append(result)
        
        return {
            "fallback_executed": True,
            "results": results
        }


class WorkflowEngine:
    """工作流执行引擎"""
    
    def __init__(self, dify_adapter, credential_manager=None):
        self.node_executor = NodeExecutor(dify_adapter, credential_manager)
    
    def execute_workflow(self, workflow: Dict[str, Any], 
                        trigger_data: Dict[str, Any],
                        env_vars: Dict[str, str] = None) -> Dict[str, Any]:
        """执行完整工作流"""
        workflow_id = workflow.get("id", "unknown")
        workflow_name = workflow.get("name", "Unnamed Workflow")
        
        # 创建执行上下文
        context = WorkflowContext(trigger_data, env_vars)
        
        start_time = time.time()
        
        try:
            # 执行节点
            nodes = workflow.get("nodes", [])
            for node in nodes:
                result = self.node_executor.execute(node, context)
                context.set_node_output(node.get("id"), result)
            
            # 计算输出
            output_mapping = workflow.get("output", {})
            final_output = context.resolve_template(output_mapping)
            
            elapsed = time.time() - start_time
            
            return {
                "workflow_id": workflow_id,
                "workflow_name": workflow_name,
                "status": "success",
                "output": final_output,
                "elapsed_seconds": elapsed,
                "execution_path": context.execution_path,
                "node_outputs": context.node_outputs
            }
        
        except Exception as e:
            elapsed = time.time() - start_time
            return {
                "workflow_id": workflow_id,
                "workflow_name": workflow_name,
                "status": "error",
                "error": str(e),
                "elapsed_seconds": elapsed,
                "execution_path": context.execution_path
            }
