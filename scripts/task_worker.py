#!/usr/bin/env python3
"""
异步任务执行器 - 在独立进程中运行

用法:
    python scripts/task_worker.py --task-id task_xxx

这个脚本由 TaskManager 通过 subprocess 调用，
在独立进程中执行任务，不受主进程退出影响。
"""

import os
import sys
import json
import argparse
import time
from datetime import datetime

# 添加技能包根目录到路径
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
sys.path.insert(0, SKILL_DIR)

from adapters.midplatform import MidPlatformAdapter
import yaml


def _save_task(task_file: str, task_data: dict):
    """保存任务状态到文件"""
    with open(task_file, 'w', encoding='utf-8') as f:
        json.dump(task_data, f, ensure_ascii=False, indent=2)


def run_task(task_id: str):
    """
    执行任务
    
    从持久化文件读取任务参数，执行，然后更新状态
    """
    # 读取任务数据
    task_file = os.path.join(
        os.environ.get("OPENCLAW_TASK_DIR", "/tmp/openclaw/tasks"),
        f"{task_id}.json"
    )
    
    if not os.path.exists(task_file):
        print(f"[Worker] 任务不存在: {task_id}")
        return
    
    with open(task_file, 'r', encoding='utf-8') as f:
        task_data = json.load(f)
    
    # 加载配置
    config_path = os.path.join(SKILL_DIR, 'config/config.yaml')
    with open(config_path, 'r') as f:
        config = yaml.safe_load(f).get('agent_bridge', {})
    
    # 创建适配器
    adapter = MidPlatformAdapter(config)
    
    # 获取参数
    params = task_data.get("params", {})
    message = params.get("message", "")
    agent_id = params.get("agent_id")
    user_id = params.get("user_id", "default")
    files = params.get("files", [])  # 已上传的文件信息 [{"fileSn": "xxx", "fileName": "xxx"}]
    
    # 获取飞书推送参数
    feishu = task_data.get("feishu", {})
    user_open_id = feishu.get("user_open_id")
    chat_id = feishu.get("chat_id")
    message_id = feishu.get("message_id")
    
    # 状态1: 标记任务开始执行
    task_data["status"] = "running"
    task_data["started_at"] = datetime.now().isoformat()
    task_data["progress"] = {"stage": "running", "message": "正在发送请求..."}
    _save_task(task_file, task_data)
    
    print(f"[Worker] 开始执行任务: {task_id}")
    print(f"[Worker] 智能体: {agent_id}, 消息: {message[:50]}...")
    
    try:
        # 状态回调函数：更新任务状态
        def on_status_change(stage: str, msg: str):
            task_data["status"] = "streaming" if stage == "streaming" else task_data["status"]
            task_data["progress"] = {"stage": stage, "message": msg, "updated_at": datetime.now().isoformat()}
            _save_task(task_file, task_data)
            print(f"[Worker] 状态更新: {stage} - {msg}")
        
        # 执行调用（使用配置的超时时间）
        result = adapter.chat(
            message=message,
            agent_id=agent_id,
            files=files,  # 传入已上传的文件信息
            user_id=user_id,
            timeout=adapter.policy_manager.connection.read_timeout,  # 使用政策配置的超时
            on_status_change=on_status_change  # 状态回调
        )
        
        # 检查是否是错误
        is_error = result.startswith("[错误]") or result.startswith("[异常]")
        
        # 推送结果到飞书
        notify_success = False
        notify_message_id = None
        notify_error = None
        
        if user_open_id:
            send_result = adapter._send_notify(
                result=result,
                user_open_id=user_open_id,
                chat_id=chat_id,
                message_id=message_id,
                is_error=is_error
            )
            notify_success = send_result.get("success", False)
            notify_message_id = send_result.get("message_id")
            notify_error = send_result.get("error")
        
        # 更新任务状态
        started_at = task_data.get("started_at")
        elapsed = None
        if started_at:
            try:
                started_dt = datetime.fromisoformat(started_at)
                elapsed = round((datetime.now() - started_dt).total_seconds(), 1)
            except:
                pass
        
        task_data["status"] = "failed" if is_error else "completed"
        task_data["result"] = result if not is_error else None
        task_data["error"] = result if is_error else None
        task_data["completed_at"] = datetime.now().isoformat()
        task_data["elapsed_seconds"] = elapsed
        
        feishu["notify_sent"] = notify_success
        feishu["notify_message_id"] = notify_message_id
        feishu["notify_error"] = notify_error
        task_data["feishu"] = feishu
        
        with open(task_file, 'w', encoding='utf-8') as f:
            json.dump(task_data, f, ensure_ascii=False, indent=2)
        
        print(f"[Worker] 任务完成: {task_id}, 状态: {task_data['status']}, 耗时: {elapsed}s")
        
    except Exception as e:
        error_msg = str(e)
        print(f"[Worker] 任务失败: {task_id}, 错误: {error_msg}")
        
        # 更新任务状态
        task_data["status"] = "failed"
        task_data["error"] = error_msg
        task_data["completed_at"] = datetime.now().isoformat()
        
        # 计算耗时
        started_at = task_data.get("started_at")
        if started_at:
            try:
                started_dt = datetime.fromisoformat(started_at)
                task_data["elapsed_seconds"] = round((datetime.now() - started_dt).total_seconds(), 1)
            except:
                pass
        
        # 尝试推送错误信息
        if user_open_id:
            try:
                send_result = adapter._send_notify(
                    result=f"❌ 任务执行失败：{error_msg}",
                    user_open_id=user_open_id,
                    chat_id=chat_id,
                    message_id=message_id,
                    is_error=True
                )
                feishu["notify_sent"] = send_result.get("success", False)
                feishu["notify_error"] = send_result.get("error")
                task_data["feishu"] = feishu
            except:
                pass
        
        with open(task_file, 'w', encoding='utf-8') as f:
            json.dump(task_data, f, ensure_ascii=False, indent=2)
        
        # 重要：以非零退出码退出，让守护进程知道任务失败
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description='异步任务执行器')
    parser.add_argument('--task-id', required=True, help='任务ID')
    args = parser.parse_args()
    
    run_task(args.task_id)


if __name__ == '__main__':
    main()
