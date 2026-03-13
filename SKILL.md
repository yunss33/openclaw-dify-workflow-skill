---
name: ai-agent-v2
description: Dify + n8n 融合工作流平台。Dify 的 LLM 能力 + n8n 的自动化编排，支持多触发器、节点控制流、凭证管理。
homepage: https://dify.ai
metadata:
  openclaw:
    emoji: "🤖"
    requires:
      bins: ["python3"]
---

# Dify + n8n 融合工作流平台

**Dify 的 LLM 能力** + **n8n 的自动化编排** = 强大的工作流平台

## 核心特性

| 特性 | Dify | n8n | 本融合平台 |
|------|------|-----|-----------|
| LLM 工作流 | ✅ | ⬜ | ✅ |
| 多触发器 | ⬜ | ✅ | ✅ |
| 节点编排 | ⬜ | ✅ | ✅ |
| 条件分支 | ⬜ | ✅ | ✅ |
| 循环处理 | ⬜ | ✅ | ✅ |
| 凭证管理 | ⬜ | ✅ | ✅ |
| 错误处理 | ⬜ | ✅ | ✅ |

## 架构概览

```
┌─────────────────────────────────────────────────────────────┐
│                    触发器层 (Triggers)                        │
│  ┌─────────┐  ┌─────────┐  ┌─────────┐  ┌─────────┐        │
│  │ Webhook │  │ Schedule│  │  Event  │  │  Manual │        │
│  │ 外部HTTP │  │ Cron定时 │  │ 事件监听 │  │ 手动触发 │        │
│  └────┬────┘  └────┬────┘  └────┬────┘  └────┬────┘        │
└───────┼────────────┼────────────┼────────────┼──────────────┘
        └────────────┴────────────┴────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│                   工作流引擎 (Workflow Engine)                 │
│                                                             │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐     │
│  │   Condition │───▶│    Loop     │───▶│  Dify Node  │     │
│  │   条件分支   │    │    循环     │    │  LLM调用    │     │
│  └─────────────┘    └─────────────┘    └─────────────┘     │
│                                              │              │
│  ┌─────────────┐    ┌─────────────┐         │              │
│  │  HTTP Node  │◀───│ Error Handler│◀────────┘              │
│  │  HTTP请求   │    │  错误处理   │                         │
│  └─────────────┘    └─────────────┘                         │
└─────────────────────────────────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│                   凭证管理 (Credentials)                       │
│  Dify API / SMTP / HTTP Auth / OAuth2 / Database ...         │
└─────────────────────────────────────────────────────────────┘
```

## 快速开始

### 1. 环境配置

```bash
# Dify 配置
export DIFY_BASE_URL="https://api.dify.ai/v1"
export DIFY_API_KEY="your-dify-api-key"

# Webhook 安全（可选）
export N8N_WEBHOOK_SECRET="your-webhook-secret"
```

### 2. 启动服务

```python
from ai_agent_v2 import WorkflowPlatform

# 初始化平台
platform = WorkflowPlatform()

# 启动 Webhook 和定时任务服务
platform.start_services()

# 检查健康状态
print(platform.health_check())
```

### 3. 执行工作流

```python
# 执行工作流
result = platform.execute_workflow(
    workflow_id="hello_world",
    trigger_data={"name": "OpenClaw"}
)
print(result)
```

## 触发器类型

### 1. Webhook 触发器

接收 HTTP 请求触发工作流：

```yaml
workflows:
  my_webhook_flow:
    name: "Webhook 示例"
    trigger:
      type: "webhook"
      path: "/my-webhook"      # 完整路径: /webhook/my-webhook
      method: "POST"           # 支持 POST/GET
    nodes:
      - id: "process"
        type: "dify_workflow"
        config:
          app_id: "my_app"
          inputs:
            data: "{{$trigger.body}}"  # 引用请求体
```

**触发 URL**：
```bash
curl -X POST http://localhost:5678/webhook/my-webhook \
  -H "Content-Type: application/json" \
  -d '{"name": "test"}'
```

### 2. 定时触发器 (Cron)

```yaml
workflows:
  daily_report:
    name: "每日报告"
    trigger:
      type: "schedule"
      cron: "0 9 * * *"        # 每天上午9点
      timezone: "Asia/Shanghai"
    nodes:
      - id: "generate"
        type: "dify_workflow"
        config:
          app_id: "report_generator"
```

### 3. 手动触发器

```yaml
workflows:
  adhoc_task:
    name: "临时任务"
    trigger:
      type: "manual"
    nodes: [...]
```

## 节点类型

### Dify 节点

**工作流节点**：
```yaml
- id: "dify_workflow_1"
  type: "dify_workflow"
  name: "生成内容"
  config:
    app_id: "my_workflow"
    inputs:
      query: "{{$trigger.body.query}}"
      style: "professional"
```

**对话节点**：
```yaml
- id: "dify_chat_1"
  type: "dify_chat"
  name: "智能对话"
  config:
    app_id: "my_chatbot"
    query: "{{$trigger.body.question}}"
    conversation_id: "{{$vars.conv_id}}"
```

### 条件节点 (IF/ELSE)

```yaml
- id: "check_condition"
  type: "condition"
  name: "检查条件"
  conditions:
    - id: "is_vip"
      rules:
        - left: "{{$trigger.body.user_type}}"
          operator: "eq"
          right: "vip"
    - id: "has_high_score"
      rules:
        - left: "{{$trigger.body.score}}"
          operator: "gt"
          right: "80"
      logic: "and"
  branches:
    - condition: "is_vip"      # 如果 is_vip 为真
      nodes:
        - id: "vip_service"
          type: "dify_chat"
          config:
            query: "提供VIP服务"
    - condition: "has_high_score"  # 如果 has_high_score 为真
      nodes:
        - id: "reward"
          type: "http_request"
          config:
            url: "https://api.example.com/reward"
    - condition: "else"        # 默认分支
      nodes:
        - id: "normal_service"
          type: "dify_chat"
          config:
            query: "普通服务"
```

**支持的运算符**：
- `eq` - 等于
- `ne` - 不等于
- `gt` - 大于
- `lt` - 小于
- `gte` - 大于等于
- `lte` - 小于等于
- `contains` - 包含
- `starts_with` - 开头是
- `ends_with` - 结尾是
- `regex` - 正则匹配
- `exists` - 存在
- `empty` - 为空

### 循环节点

```yaml
- id: "process_items"
  type: "loop"
  name: "处理列表"
  config:
    type: "for_each"           # for_each / while
    items: "{{$trigger.body.items}}"  # 数组
    max_iterations: 100        # 防止无限循环
  loop_body:
    - id: "process_single"
      type: "dify_workflow"
      config:
        inputs:
          item: "{{process_items.current}}"  # 当前项
          index: "{{process_items.index}}"   # 当前索引
    - id: "save_result"
      type: "http_request"
      config:
        method: "POST"
        url: "https://api.example.com/save"
        body: "{{process_single.outputs}}"
```

### HTTP 请求节点

```yaml
- id: "call_api"
  type: "http_request"
  name: "调用外部API"
  config:
    method: "POST"
    url: "https://api.example.com/data"
    headers:
      Authorization: "Bearer {{$env.API_TOKEN}}"
      Content-Type: "application/json"
    body:
      data: "{{$trigger.body}}"
      source: "dify_workflow"
    timeout: 30
```

### 等待节点

```yaml
- id: "wait_a_moment"
  type: "wait"
  name: "等待"
  config:
    seconds: 5                 # 等待5秒
    max_wait: 3600            # 最大等待1小时
```

## 错误处理

### 节点级错误处理

```yaml
- id: "risky_operation"
  type: "dify_workflow"
  name: "风险操作"
  config:
    app_id: "unstable_api"
  on_error:
    strategy: "retry"          # retry / stop / continue / fallback
    max_retries: 3
    retry_interval: 5
    fallback:                  # strategy=fallback 时执行
      - id: "backup_plan"
        type: "dify_workflow"
        config:
          app_id: "stable_backup"
      - id: "notify_admin"
        type: "http_request"
        config:
          method: "POST"
          url: "{{$env.WEBHOOK_URL}}"
          body:
            text: "主服务失败，已切换备用方案"
```

## 凭证管理

### 配置凭证

```yaml
workflow_platform:
  credentials:
    dify_production:
      type: "dify_api"
      data:
        api_key: "app-xxxxxx"
        base_url: "https://api.dify.ai/v1"
    
    smtp_gmail:
      type: "smtp"
      data:
        host: "smtp.gmail.com"
        port: 587
        user: "{{$env.GMAIL_USER}}"      # 引用环境变量
        password: "{{$env.GMAIL_PASS}}"
    
    internal_api:
      type: "http_header"
      data:
        headers:
          X-API-Key: "{{$env.INTERNAL_API_KEY}}"
        test_url: "https://internal.api/health"
```

### 支持的凭证类型

| 类型 | 说明 | 字段 |
|------|------|------|
| `dify_api` | Dify API Key | `api_key`, `base_url` |
| `http_basic` | HTTP Basic Auth | `username`, `password` |
| `http_header` | HTTP Header Auth | `headers` |
| `oauth2` | OAuth2 | `client_id`, `client_secret`, `access_token` |
| `smtp` | SMTP 邮件 | `host`, `port`, `user`, `password` |
| `postgres` | PostgreSQL | `host`, `port`, `database`, `user`, `password` |

### 在节点中使用凭证

```yaml
- id: "send_email"
  type: "smtp"
  credential: "smtp_gmail"     # 引用凭证
  config:
    to: "user@example.com"
    subject: "工作流结果"
    body: "{{previous_node.outputs}}"
```

## 变量引用语法

### 触发器数据

```yaml
"{{$trigger.body.name}}"           # POST 请求体中的 name 字段
"{{$trigger.query.id}}"            # URL 查询参数 id
"{{$trigger.headers.authorization}}"  # 请求头
"{{$trigger.method}}"              # HTTP 方法
```

### 环境变量

```yaml
"{{$env.DIFY_API_KEY}}"
"{{$env.HOSTNAME}}"
```

### 节点输出

```yaml
"{{node_id.outputs.result}}"
"{{node_id.outputs.tokens}}"
"{{node_id.answer}}"              # 对话节点的回答
```

### 循环变量

```yaml
"{{loop_id.current}}"              # 当前项
"{{loop_id.index}}"                # 当前索引
"{{loop_id.total}}"                # 总数
"{{loop_id.count}}"                # 已处理数量
```

## 完整示例

### 智能客服工作流

```yaml
workflows:
  smart_customer_service:
    name: "智能客服"
    description: "自动处理客户咨询"
    trigger:
      type: "webhook"
      path: "/customer-service"
    
    nodes:
      # 1. 分类客户问题
      - id: "classify"
        type: "dify_workflow"
        name: "问题分类"
        config:
          app_id: "classifier"
          inputs:
            query: "{{$trigger.body.message}}"
      
      # 2. 根据类别分流
      - id: "route"
        type: "condition"
        name: "路由"
        conditions:
          - id: "is_technical"
            rules:
              - left: "{{classify.outputs.category}}"
                operator: "eq"
                right: "technical"
          - id: "is_sales"
            rules:
              - left: "{{classify.outputs.category}}"
                operator: "eq"
                right: "sales"
        branches:
          - condition: "is_technical"
            nodes:
              - id: "tech_support"
                type: "dify_chat"
                config:
                  app_id: "tech_bot"
                  query: "{{$trigger.body.message}}"
          
          - condition: "is_sales"
            nodes:
              - id: "sales_support"
                type: "dify_chat"
                config:
                  app_id: "sales_bot"
                  query: "{{$trigger.body.message}}"
          
          - condition: "else"
            nodes:
              - id: "general_support"
                type: "dify_chat"
                config:
                  app_id: "general_bot"
                  query: "{{$trigger.body.message}}"
      
      # 3. 记录到 CRM
      - id: "log_crm"
        type: "http_request"
        name: "记录CRM"
        config:
          method: "POST"
          url: "https://crm.example.com/logs"
          headers:
            Authorization: "Bearer {{$env.CRM_TOKEN}}"
          body:
            customer: "{{$trigger.body.customer_id}}"
            message: "{{$trigger.body.message}}"
            response: "{{route.outputs.answer}}"
            category: "{{classify.outputs.category}}"
        on_error:
          strategy: "continue"    # CRM记录失败不影响主流程
    
    output:
      answer: "{{route.outputs.answer}}"
      category: "{{classify.outputs.category}}"
      handled_at: "{{$env.CURRENT_TIME}}"
```

### 批量处理工作流

```yaml
workflows:
  batch_processor:
    name: "批量文档处理"
    trigger:
      type: "webhook"
    
    nodes:
      - id: "validate_input"
        type: "condition"
        conditions:
          - id: "has_documents"
            rules:
              - left: "{{$trigger.body.documents}}"
                operator: "exists"
        branches:
          - condition: "has_documents"
            nodes:
              - id: "process_docs"
                type: "loop"
                config:
                  type: "for_each"
                  items: "{{$trigger.body.documents}}"
                loop_body:
                  - id: "analyze"
                    type: "dify_workflow"
                    config:
                      app_id: "doc_analyzer"
                      inputs:
                        doc_url: "{{process_docs.current.url}}"
                  
                  - id: "store_result"
                    type: "http_request"
                    config:
                      method: "POST"
                      url: "https://db.example.com/results"
                      body:
                        doc_id: "{{process_docs.current.id}}"
                        analysis: "{{analyze.outputs}}"
          
          - condition: "else"
            nodes:
              - id: "error_response"
                type: "dify_chat"
                config:
                  query: "请提供文档列表"
    
    output:
      processed: "{{process_docs.count}}"
      results: "{{process_docs.results}}"
```

## API 参考

### 执行工作流

```bash
# 手动触发
python -c "
from ai_agent_v2 import WorkflowPlatform
p = WorkflowPlatform()
result = p.execute_workflow('my_workflow', {'name': 'test'})
print(result)
"
```

### 管理凭证

```bash
# 列出凭证
python -c "
from ai_agent_v2 import WorkflowPlatform
p = WorkflowPlatform()
print(p.list_credentials())
"

# 测试凭证
python -c "
from ai_agent_v2 import WorkflowPlatform
p = WorkflowPlatform()
print(p.test_credential('dify_production'))
"
```

### Webhook 管理

```bash
# 获取 Webhook URL
python -c "
from ai_agent_v2 import WorkflowPlatform
p = WorkflowPlatform()
print(p.get_webhook_url('my_webhook_flow'))
"

# 手动触发 Webhook
python -c "
from ai_agent_v2 import WorkflowPlatform
p = WorkflowPlatform()
result = p.trigger_webhook('my_webhook_flow', {'test': 'data'})
print(result)
"
```

## 目录结构

```
ai-agent-v2/
├── config/
│   └── config.yaml              # 配置文件
├── adapters/
│   └── dify.py                  # Dify 适配器
├── engine/
│   ├── node_engine.py           # 节点执行引擎
│   ├── webhook_server.py        # Webhook 服务
│   └── credentials.py           # 凭证管理
├── scripts/
│   └── agent.py                 # CLI 工具
├── SKILL.md                     # 本文档
└── __init__.py                  # 核心平台类
```

## 故障排查

### 检查平台状态

```bash
python -c "
from ai_agent_v2 import WorkflowPlatform
p = WorkflowPlatform()
print(p.health_check())
"
```

### 常见问题

| 问题 | 原因 | 解决 |
|------|------|------|
| Webhook 无法访问 | 端口被占用 | 修改 `triggers.webhook.port` |
| 凭证测试失败 | 环境变量未设置 | 检查 `$env.XXX` 引用 |
| 变量解析失败 | 语法错误 | 确保使用 `{{$trigger.xxx}}` 格式 |
| 循环不执行 | items 不是数组 | 检查传入数据格式 |
| 条件判断错误 | 运算符不支持 | 使用支持的运算符列表 |

## 与原版 n8n 的区别

| 特性 | n8n | 本融合平台 |
|------|-----|-----------|
| 可视化编辑器 | ✅ 有 | ⬜ 配置文件 |
| 自托管 | ✅ | ✅ |
| LLM 节点 | ⚠️ 需配置 | ✅ 内置 Dify |
| 节点类型 | 400+ | 核心节点 + Dify |
| 社区生态 | 丰富 | 专注 LLM 工作流 |

适合场景：
- 需要 LLM 能力的自动化工作流
- 已有 Dify 应用需要编排
- 偏好代码/配置管理
