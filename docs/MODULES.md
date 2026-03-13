# 模块作用说明

本文档按目录说明每个文件的主要作用，便于维护和协作。

## 根目录

- `__init__.py`：项目主入口，定义 `WorkflowPlatform`，负责加载配置、初始化组件、执行工作流。
- `async_workflow.py`：异步编排封装，提交任务后后台轮询状态并推送结果。
- `bot_pusher.py`：以机器人身份向目标渠道推送结果消息。
- `error_handler.py`：统一错误分类、恢复建议和错误日志。
- `progress.py`：任务进度追踪与临时进度文件管理。
- `smart_router.py`：根据历史耗时自动选择同步/异步调用策略。
- `status.py`：标准状态模型定义（状态枚举、结果对象、结果文件工具）。
- `status_query.py`：状态查询接口，聚合任务状态、进度、结果、错误信息。
- `storage.py`：结果存储（文本与多媒体资源）和结构化输出。

## adapters/

- `adapters/dify.py`：Dify API 适配器，支持 workflow/chat 调用、会话查询、文件上传。
- `adapters/midplatform.py`：中台智能体适配器，封装会话、运行、上传、异步任务提交等能力。
- `adapters/__init__.py`：适配器包初始化文件。

## engine/

- `engine/node_engine.py`：节点执行核心（条件判断、循环、错误策略、节点调度）。
- `engine/webhook_server.py`：Webhook 触发服务与 Cron 调度触发器。
- `engine/credentials.py`：凭证管理（解析、读取、存储、字段提取）。
- `engine/__init__.py`：引擎包初始化文件。

## scripts/

- `scripts/agent.py`：CLI 入口，支持 workflow/chat/health/list-apps 等命令。
- `scripts/task_daemon.py`：任务守护进程，扫描 pending 任务并拉起 worker。
- `scripts/task_worker.py`：单任务执行器，在独立进程内执行任务并更新状态。

## utils/

- `utils/task_manager.py`：任务生命周期管理（创建、更新、完成、失败、持久化、清理）。
- `utils/policy_manager.py`：策略管理（功能开关、结果策略、连接策略）。
- `utils/result_store.py`：长结果落盘，避免直接返回超长内容。
- `utils/feishu_sender.py`：飞书 API 直接发送消息能力。
- `utils/__init__.py`：工具包初始化文件。

## config/

- `config/config.yaml`：主配置文件（工作流、触发器、连接、策略等）。
- `config/config.yaml.bak`：配置备份文件。

