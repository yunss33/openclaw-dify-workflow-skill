#!/usr/bin/env python3
"""
Dify 多工作流异步调用平台 - CLI 入口

命令列表:
    workflow      - 执行工作流
    chat          - 对话型应用调用
    upload-file   - 上传文件
    list-apps     - 列出应用/工作流
    recommend     - 推荐应用
    conversations - 获取会话列表
    history       - 获取对话历史
    health        - 健康检查
"""

import sys
import os
import json
import argparse
from typing import Dict, Any, List

# 添加技能包根目录到路径
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)
sys.path.insert(0, SKILL_DIR)

from adapters.dify import DifyAdapter, DifyError
import yaml


def load_config() -> Dict[str, Any]:
    """加载配置"""
    config_path = os.path.join(SKILL_DIR, 'config', 'config.yaml')
    if not os.path.exists(config_path):
        print(json.dumps({"error": f"配置文件不存在: {config_path}"}, ensure_ascii=False))
        sys.exit(1)
    
    with open(config_path, 'r', encoding='utf-8') as f:
        full_config = yaml.safe_load(f) or {}
        return full_config.get('dify_bridge', {})


def create_adapter() -> DifyAdapter:
    """创建 Dify 适配器"""
    config = load_config()
    return DifyAdapter(config)


def cmd_workflow(args):
    """执行工作流"""
    try:
        adapter = create_adapter()
        
        # 解析输入参数
        inputs = {}
        if args.inputs:
            for item in args.inputs:
                if '=' in item:
                    key, value = item.split('=', 1)
                    inputs[key] = value
        
        result = adapter.run_workflow(
            inputs=inputs,
            app_id=args.app_id,
            user=args.user
        )
        
        print(json.dumps(result, ensure_ascii=False, indent=2))
        
    except DifyError as e:
        print(json.dumps({"error": e.message, "error_type": e.error_type}, ensure_ascii=False))
        sys.exit(1)
    except Exception as e:
        print(json.dumps({"error": str(e), "error_type": "unknown"}, ensure_ascii=False))
        sys.exit(1)


def cmd_chat(args):
    """对话型应用调用"""
    try:
        adapter = create_adapter()
        
        # 解析输入参数
        inputs = {}
        if args.inputs:
            for item in args.inputs:
                if '=' in item:
                    key, value = item.split('=', 1)
                    inputs[key] = value
        
        result = adapter.chat_message(
            query=args.query,
            app_id=args.app_id,
            conversation_id=args.conversation_id,
            inputs=inputs,
            user=args.user
        )
        
        print(json.dumps(result, ensure_ascii=False, indent=2))
        
    except DifyError as e:
        print(json.dumps({"error": e.message, "error_type": e.error_type}, ensure_ascii=False))
        sys.exit(1)
    except Exception as e:
        print(json.dumps({"error": str(e), "error_type": "unknown"}, ensure_ascii=False))
        sys.exit(1)


def cmd_upload_file(args):
    """上传文件"""
    try:
        adapter = create_adapter()
        
        if not os.path.exists(args.file):
            print(json.dumps({"error": f"文件不存在: {args.file}"}, ensure_ascii=False))
            sys.exit(1)
        
        result = adapter.upload_file(
            file_path=args.file,
            app_id=args.app_id,
            user=args.user
        )
        
        print(json.dumps(result, ensure_ascii=False, indent=2))
        
    except DifyError as e:
        print(json.dumps({"error": e.message, "error_type": e.error_type}, ensure_ascii=False))
        sys.exit(1)
    except Exception as e:
        print(json.dumps({"error": str(e), "error_type": "unknown"}, ensure_ascii=False))
        sys.exit(1)


def cmd_list_apps(args):
    """列出应用/工作流"""
    try:
        adapter = create_adapter()
        apps = adapter.list_apps()
        
        # 格式化输出
        result = []
        for app in apps:
            result.append({
                'id': app['id'],
                'name': app['name'],
                'type': app.get('type', 'workflow'),
                'description': app.get('description', ''),
                'tags': app.get('tags', [])
            })
        
        print(json.dumps(result, ensure_ascii=False, indent=2))
        
    except Exception as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False))
        sys.exit(1)


def cmd_recommend(args):
    """推荐应用"""
    try:
        adapter = create_adapter()
        app_id = adapter.recommend_app(args.message)
        
        # 获取应用详情
        app = adapter.get_app(app_id)
        
        result = {
            'recommended_app': app_id,
            'app_name': app['name'] if app else 'Unknown',
            'type': app.get('type', 'unknown') if app else 'unknown'
        }
        
        print(json.dumps(result, ensure_ascii=False, indent=2))
        
    except Exception as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False))
        sys.exit(1)


def cmd_conversations(args):
    """获取会话列表"""
    try:
        adapter = create_adapter()
        conversations = adapter.get_conversations(
            app_id=args.app_id,
            user=args.user,
            limit=args.limit
        )
        
        print(json.dumps(conversations, ensure_ascii=False, indent=2))
        
    except Exception as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False))
        sys.exit(1)


def cmd_history(args):
    """获取对话历史"""
    try:
        adapter = create_adapter()
        
        if not args.conversation_id:
            print(json.dumps({"error": "缺少 conversation_id 参数"}, ensure_ascii=False))
            sys.exit(1)
        
        messages = adapter.get_chat_history(
            conversation_id=args.conversation_id,
            app_id=args.app_id,
            user=args.user,
            limit=args.limit
        )
        
        print(json.dumps(messages, ensure_ascii=False, indent=2))
        
    except Exception as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False))
        sys.exit(1)


def cmd_health(args):
    """健康检查"""
    try:
        config = load_config()
        adapter = create_adapter()
        apps = adapter.list_apps()
        
        result = {
            'status': 'healthy',
            'version': '3.0.0',
            'base_url': config.get('base_url', ''),
            'apps_count': len(apps),
            'apps': [a['id'] for a in apps]
        }
        
        print(json.dumps(result, ensure_ascii=False, indent=2))
        
    except Exception as e:
        print(json.dumps({
            'status': 'unhealthy',
            'error': str(e)
        }, ensure_ascii=False))
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description='Dify 多工作流异步调用平台',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
示例:
  # 执行工作流
  python agent.py workflow --app-id my_workflow --inputs "key1=value1" --inputs "key2=value2"
  
  # 对话
  python agent.py chat --app-id my_chatbot --query "你好"
  
  # 上传文件
  python agent.py upload-file --file /path/to/file.pdf
  
  # 列出应用
  python agent.py list-apps
  
  # 推荐应用
  python agent.py recommend --message "帮我写一篇文章"
        '''
    )
    
    subparsers = parser.add_subparsers(dest='command', help='可用命令')
    
    # workflow 命令
    workflow_parser = subparsers.add_parser('workflow', help='执行工作流')
    workflow_parser.add_argument('--app-id', '-a', help='工作流ID')
    workflow_parser.add_argument('--inputs', '-i', action='append', help='输入参数 (key=value)')
    workflow_parser.add_argument('--user', '-u', help='用户标识')
    workflow_parser.set_defaults(func=cmd_workflow)
    
    # chat 命令
    chat_parser = subparsers.add_parser('chat', help='对话型应用调用')
    chat_parser.add_argument('--app-id', '-a', help='应用ID')
    chat_parser.add_argument('--query', '-q', required=True, help='用户输入')
    chat_parser.add_argument('--conversation-id', '-c', help='会话ID（继续对话）')
    chat_parser.add_argument('--inputs', '-i', action='append', help='额外输入参数')
    chat_parser.add_argument('--user', '-u', help='用户标识')
    chat_parser.set_defaults(func=cmd_chat)
    
    # upload-file 命令
    upload_parser = subparsers.add_parser('upload-file', help='上传文件')
    upload_parser.add_argument('--file', '-f', required=True, help='文件路径')
    upload_parser.add_argument('--app-id', '-a', help='应用ID')
    upload_parser.add_argument('--user', '-u', help='用户标识')
    upload_parser.set_defaults(func=cmd_upload_file)
    
    # list-apps 命令
    list_parser = subparsers.add_parser('list-apps', help='列出应用/工作流')
    list_parser.set_defaults(func=cmd_list_apps)
    
    # recommend 命令
    recommend_parser = subparsers.add_parser('recommend', help='推荐应用')
    recommend_parser.add_argument('--message', '-m', required=True, help='消息内容')
    recommend_parser.set_defaults(func=cmd_recommend)
    
    # conversations 命令
    conv_parser = subparsers.add_parser('conversations', help='获取会话列表')
    conv_parser.add_argument('--app-id', '-a', help='应用ID')
    conv_parser.add_argument('--user', '-u', help='用户标识')
    conv_parser.add_argument('--limit', '-l', type=int, default=20, help='数量限制')
    conv_parser.set_defaults(func=cmd_conversations)
    
    # history 命令
    history_parser = subparsers.add_parser('history', help='获取对话历史')
    history_parser.add_argument('--conversation-id', '-c', required=True, help='会话ID')
    history_parser.add_argument('--app-id', '-a', help='应用ID')
    history_parser.add_argument('--user', '-u', help='用户标识')
    history_parser.add_argument('--limit', '-l', type=int, default=20, help='数量限制')
    history_parser.set_defaults(func=cmd_history)
    
    # health 命令
    health_parser = subparsers.add_parser('health', help='健康检查')
    health_parser.set_defaults(func=cmd_health)
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        sys.exit(1)
    
    args.func(args)


if __name__ == '__main__':
    main()
