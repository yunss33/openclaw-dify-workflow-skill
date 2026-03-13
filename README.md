# ai-agent-v2

一个以 Python 实现的工作流与智能体调度项目，聚合了两类能力：
- Dify 工作流/对话应用调用
- 中台智能体调用与异步任务编排（含飞书消息推送）

## 项目作用

本项目用于将“触发 -> 调度 -> 执行 -> 状态追踪 -> 结果存储/推送”串成统一流程，支持同步与异步两种调用模式。

## 核心能力

- 工作流平台入口：`WorkflowPlatform`（`__init__.py`）
- 节点执行引擎：条件、循环、错误策略、Dify 节点（`engine/node_engine.py`）
- Webhook / 定时触发：`engine/webhook_server.py`
- Dify API 适配：`adapters/dify.py`
- 中台智能体适配：`adapters/midplatform.py`
- 异步任务系统：`utils/task_manager.py` + `scripts/task_daemon.py` + `scripts/task_worker.py`
- 结果与状态管理：`storage.py`、`status.py`、`status_query.py`、`progress.py`
- 飞书直发与机器人推送：`utils/feishu_sender.py`、`bot_pusher.py`

## 目录结构

```text
.
├─ adapters/         # 外部平台适配层（Dify / 中台）
├─ engine/           # 工作流引擎、凭证、触发器
├─ scripts/          # CLI、任务守护进程、任务 Worker
├─ utils/            # 任务、策略、结果存储、飞书工具
├─ config/           # 配置文件
├─ __init__.py       # WorkflowPlatform 入口
└─ docs/             # 项目文档
```

## 快速开始

1. 安装依赖

```bash
pip install -r requirements.txt
```

2. 配置环境变量（至少配置 Dify）

```bash
set DIFY_BASE_URL=https://api.dify.ai/v1
set DIFY_API_KEY=your-api-key
```

3. 调用 CLI（示例）

```bash
python scripts/agent.py health
```

## 文档索引

- 模块作用与入口：`docs/MODULES.md`
- 命名规范与约束：`docs/NAMING.md`

