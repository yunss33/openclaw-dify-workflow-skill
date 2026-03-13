# openclaw-dify-workflow-skill

A lightweight Python skill that combines Dify AI workflows with n8n-style orchestration.

## What It Does

- Triggers workflows via webhook and schedule
- Routes tasks in sync or async mode
- Executes node-based workflow logic (conditions, loops, retries)
- Tracks task status and stores long results
- Pushes results to Feishu

## Quick Start

```bash
pip install -r requirements.txt
set DIFY_BASE_URL=https://api.dify.ai/v1
set DIFY_API_KEY=your-api-key
python scripts/agent.py health
```

## Structure

```text
adapters/   Platform adapters (Dify / Midplatform)
engine/     Workflow engine, credentials, triggers
scripts/    CLI and async task workers
utils/      Task, policy, result, and Feishu utilities
config/     YAML configuration
docs/       Module and naming docs
```

## Docs

- `docs/MODULES.md`
- `docs/NAMING.md`
