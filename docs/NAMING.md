# 命名规范

本项目统一采用以下命名规则，保证“名字符合且可读”。

## Python 代码

- 文件名：`snake_case.py`，例如 `task_manager.py`。
- 类名：`PascalCase`，例如 `WorkflowPlatform`。
- 函数/方法：`snake_case`，例如 `execute_workflow`。
- 常量：`UPPER_SNAKE_CASE`，例如 `DEFAULT_TASK_TTL`。
- 私有成员：前缀 `_`，例如 `_load_config`。

## 目录与模块

- 目录名：短小、语义化、全小写，例如 `adapters`、`engine`、`utils`。
- 适配层命名：`adapters/<platform>.py`，例如 `adapters/dify.py`。
- 脚本入口命名：`scripts/<purpose>.py`，例如 `scripts/task_worker.py`。

## 配置与环境变量

- YAML 键名：`snake_case`，分层组织。
- 环境变量：`UPPER_SNAKE_CASE`，例如 `DIFY_API_KEY`、`OPENCLAW_TASK_DIR`。
- 敏感信息不硬编码到仓库，优先使用环境变量引用。

## 任务与文件命名

- 任务 ID：`task-<12位随机十六进制>`（如 `task-a1b2c3d4e5f6`）。
- 结果文件建议：`result_<timestamp>_<suffix>.json`。
- 错误文件建议：`error_<task_id>.json`。

## 文档命名

- 项目主文档：`README.md`。
- 规范类文档：`docs/<TOPIC>.md`，主题名全大写，例如 `docs/MODULES.md`、`docs/NAMING.md`。
- 文档标题与内容需和当前代码实现保持一致。

