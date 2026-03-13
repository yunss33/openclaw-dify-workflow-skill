#!/usr/bin/env python3
"""
任务队列守护进程 - 常驻后台执行任务

启动方式:
    python scripts/task_daemon.py start    # 启动
    python scripts/task_daemon.py stop     # 停止
    python scripts/task_daemon.py status   # 状态

工作流程:
1. 监控任务目录 /tmp/openclaw/tasks/
2. 发现 pending 状态的任务
3. 执行任务并更新状态
4. 推送结果到飞书
"""

import os
import sys
import json
import time
import signal
import argparse
import subprocess
from datetime import datetime
from typing import Dict, Any, Optional

# 添加技能包根目录到路径
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
sys.path.insert(0, SKILL_DIR)

# 任务目录
TASK_DIR = os.environ.get("OPENCLAW_TASK_DIR", "/tmp/openclaw/tasks")
PID_FILE = "/tmp/openclaw/task_daemon.pid"
LOG_FILE = "/tmp/openclaw/task_daemon.log"

# 并发控制
MAX_WORKERS = 10
active_tasks = {}  # task_id -> process


def log(message: str):
    """写入日志"""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    log_line = f"[{timestamp}] {message}\n"
    print(log_line, end='')
    try:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        with open(LOG_FILE, 'a', encoding='utf-8') as f:
            f.write(log_line)
    except:
        pass


def get_pending_tasks() -> list:
    """获取待执行的任务"""
    tasks = []
    try:
        for filename in os.listdir(TASK_DIR):
            if not filename.endswith('.json'):
                continue
            filepath = os.path.join(TASK_DIR, filename)
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                if data.get("status") == "pending":
                    tasks.append(data)
            except:
                pass
    except Exception as e:
        log(f"读取任务目录失败: {e}")
    return tasks


def execute_task(task_data: Dict[str, Any]) -> subprocess.Popen:
    """
    在子进程中执行任务
    """
    task_id = task_data.get("task_id")
    
    # 启动 worker 进程
    worker_script = os.path.join(SKILL_DIR, 'scripts', 'task_worker.py')
    process = subprocess.Popen(
        [sys.executable, worker_script, '--task-id', task_id],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        start_new_session=False  # 作为子进程，可以被管理
    )
    
    return process


def run_daemon():
    """运行守护进程主循环"""
    # 写入 PID 文件
    os.makedirs(os.path.dirname(PID_FILE), exist_ok=True)
    with open(PID_FILE, 'w') as f:
        f.write(str(os.getpid()))
    
    log("守护进程启动")
    
    # 初始化：清理僵尸进程
    cleanup_zombies()
    
    while True:
        try:
            # 1. 清理已完成的子进程
            cleanup_zombies()
            
            # 2. 检查并发限制
            if len(active_tasks) >= MAX_WORKERS:
                time.sleep(1)
                continue
            
            # 3. 获取待执行任务
            pending_tasks = get_pending_tasks()
            
            # 4. 执行任务
            for task_data in pending_tasks:
                task_id = task_data.get("task_id")
                
                # 检查是否已在执行
                if task_id in active_tasks:
                    continue
                
                # 检查并发限制
                if len(active_tasks) >= MAX_WORKERS:
                    break
                
                # 启动任务
                log(f"启动任务: {task_id}")
                process = execute_task(task_data)
                active_tasks[task_id] = process
            
            # 5. 短暂休眠
            time.sleep(0.5)
            
        except KeyboardInterrupt:
            log("收到中断信号，停止守护进程")
            break
        except Exception as e:
            log(f"守护进程异常: {e}")
            time.sleep(5)
    
    # 清理所有子进程
    for task_id, process in active_tasks.items():
        try:
            process.terminate()
        except:
            pass
    
    log("守护进程退出")


def cleanup_zombies():
    """清理已完成的子进程"""
    global active_tasks
    completed = []
    
    for task_id, process in active_tasks.items():
        retcode = process.poll()
        if retcode is not None:
            completed.append(task_id)
            log(f"任务完成: {task_id}, 退出码: {retcode}")
    
    for task_id in completed:
        del active_tasks[task_id]


def start_daemon():
    """启动守护进程（后台运行）"""
    # 检查是否已运行
    if is_running():
        print("守护进程已在运行")
        return
    
    # 后台启动
    subprocess.Popen(
        [sys.executable, __file__, '_run'],
        stdout=open(os.devnull, 'w'),
        stderr=open(os.devnull, 'w'),
        stdin=open(os.devnull, 'r'),
        start_new_session=True
    )
    
    print("守护进程已启动")
    log("守护进程启动命令已发送")


def stop_daemon():
    """停止守护进程"""
    if not os.path.exists(PID_FILE):
        print("守护进程未运行")
        return
    
    try:
        with open(PID_FILE, 'r') as f:
            pid = int(f.read().strip())
        
        os.kill(pid, signal.SIGTERM)
        os.remove(PID_FILE)
        print("守护进程已停止")
    except ProcessLookupError:
        print("守护进程未运行")
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)
    except Exception as e:
        print(f"停止失败: {e}")


def is_running() -> bool:
    """检查守护进程是否运行"""
    if not os.path.exists(PID_FILE):
        return False
    
    try:
        with open(PID_FILE, 'r') as f:
            pid = int(f.read().strip())
        
        # 检查进程是否存在
        os.kill(pid, 0)
        return True
    except:
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)
        return False


def status():
    """显示守护进程状态"""
    if is_running():
        with open(PID_FILE, 'r') as f:
            pid = f.read().strip()
        print(f"守护进程运行中 (PID: {pid})")
        print(f"活跃任务数: {len(active_tasks)}")
    else:
        print("守护进程未运行")


def main():
    parser = argparse.ArgumentParser(description='任务队列守护进程')
    parser.add_argument('command', choices=['start', 'stop', 'status', '_run'],
                        help='命令: start(启动) / stop(停止) / status(状态) / _run(内部运行)')
    args = parser.parse_args()
    
    if args.command == 'start':
        start_daemon()
    elif args.command == 'stop':
        stop_daemon()
    elif args.command == 'status':
        status()
    elif args.command == '_run':
        # 内部运行模式
        os.makedirs(os.path.dirname(PID_FILE), exist_ok=True)
        with open(PID_FILE, 'w') as f:
            f.write(str(os.getpid()))
        run_daemon()


if __name__ == '__main__':
    main()
