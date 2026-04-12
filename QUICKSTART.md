# AI 驱动研发体系 — 操作手册

> 5-10 分钟内从零开始运行本项目

---

## 1. 环境要求

| 依赖 | 最低版本 | 验证命令 |
|------|---------|---------|
| Python | 3.11+ | `python --version` |
| Node.js | 18+ | `node --version` |
| npm | 9+ | `npm --version` |

## 2. 快速启动

### 方式一：一键脚本
```powershell
cd E:\AI_Generated_Projects\agent_dev
.\start.ps1
```

### 方式二：手动启动
```powershell
pip install -e ".[infra,dev]"
cd frontend && npm install && npx vite build && cd ..
python run_server.py
```

启动后访问：
- **前端仪表盘**: http://localhost:8000/
- **API 文档**: http://localhost:8000/docs
- **健康检查**: http://localhost:8000/api/v1/health

## 3. 启用 LLM（核心步骤）

系统默认以**规则引擎回退模式**运行，所有 Agent 使用内置规则逻辑。要启用 AI 能力：

```powershell
# 使用 Claude（推荐）
$env:ANTHROPIC_API_KEY = "sk-ant-..."
$env:LLM_PROVIDER = "anthropic"
python run_server.py

# 使用 OpenAI
$env:OPENAI_API_KEY = "sk-..."
$env:LLM_PROVIDER = "openai"

# 使用 DeepSeek（性价比高）
$env:DEEPSEEK_API_KEY = "sk-..."
$env:LLM_PROVIDER = "deepseek"
```

也可通过 API 动态配置：
```bash
curl -X POST http://localhost:8000/api/v1/llm/configure \
  -H "Content-Type: application/json" \
  -d '{"provider": "anthropic", "api_key": "sk-ant-...", "model": "claude-sonnet-4-20250514"}'
```

验证 LLM 状态：
```bash
curl http://localhost:8000/api/v1/llm/status
# "available": true → LLM 就绪
# "available": false → 规则回退模式
```

## 4. 环境变量配置

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `LLM_PROVIDER` | `anthropic` | LLM 供应商 (anthropic/openai/deepseek) |
| `ANTHROPIC_API_KEY` | 空 | Claude API Key |
| `OPENAI_API_KEY` | 空 | OpenAI API Key |
| `DEEPSEEK_API_KEY` | 空 | DeepSeek API Key |
| `LLM_TIMEOUT_SECONDS` | `30` | LLM 调用超时（秒） |
| `LLM_MAX_RETRIES` | `2` | LLM 调用最大重试次数 |
| `LOG_LEVEL` | `INFO` | 日志级别 (DEBUG/INFO/WARNING/ERROR) |
| `UVICORN_HOST` | `0.0.0.0` | 服务监听地址 |
| `UVICORN_PORT` | `8000` | 服务监听端口 |
| `UVICORN_RELOAD` | `true` | 是否启用热重载（生产设为 false） |
| `UVICORN_WORKERS` | `1` | 工作进程数（>1时自动关闭reload） |
| `CORS_ORIGINS` | `http://localhost:3000,http://localhost:5173` | CORS 允许的源（逗号分隔） |

## 5. 前端操作指南

### Agent 面板（新增）
1. 打开 http://localhost:8000/ → 点击 **Agent** 标签
2. 查看 LLM 状态（是否就绪、调用次数、Token 消耗）
3. 选择 Agent 类型 → 点击 **运行**
4. 查看运行结果（包含 `llm_used` 标识是否使用了 LLM）

### 工作流面板
1. 在 Agent 标签页 → 选择工作流模板 → 点击 **运行**
2. 三个预置模板：
   - `requirement_only`: 仅需求分析
   - `code_gen_pipeline`: 需求分析 → 代码生成 → 测试生成
   - `full_dev_pipeline`: 完整研发流水线

### 指标监控
- **总览**: 效率/质量/协作/采纳四大维度指标
- **告警**: 活跃告警列表，支持确认/解决操作
- **健康**: 各组件健康状态

## 6. 核心 API 速查

### LLM 配置
```bash
GET  /api/v1/llm/status       # LLM 状态（含调用统计）
POST /api/v1/llm/configure    # 动态配置 LLM
```

### Agent 调用
```bash
POST /api/v1/agents/run       # 运行 Agent（返回 llm_used/token_usage）
GET  /api/v1/agents/types     # Agent 类型列表
```

### 工作流
```bash
POST /api/v1/workflows/run    # 执行工作流
GET  /api/v1/workflows/templates
```

### 文档管理
```bash
POST /api/v1/documents        # 创建文档
POST /api/v1/documents/adapt  # 格式转换（Markdown/Confluence/Jira/Office → UDS）
```

### 指标 & 告警
```bash
GET  /api/v1/metrics/snapshot?period=day
GET  /api/v1/alerts/active
POST /api/v1/alerts/{id}/acknowledge
```

## 7. 快速体验示例

### 运行需求分析 Agent
```bash
curl -X POST http://localhost:8000/api/v1/agents/run \
  -H "Content-Type: application/json" \
  -d '{
    "agent_type": "requirement_analysis",
    "input_data": {
      "document_type": "PRD",
      "metadata": {"id": "PRD-login-001", "title": "用户登录", "author": "张三"},
      "requirements": [
        {"id": "REQ-1", "title": "登录功能", "description": "支持邮箱和手机号登录"}
      ]
    }
  }'
```

### 执行完整开发工作流
```bash
curl -X POST http://localhost:8000/api/v1/workflows/run \
  -H "Content-Type: application/json" \
  -d '{
    "workflow_id": "full_dev_pipeline",
    "initial_context": {
      "document_type": "PRD",
      "metadata": {"id": "PRD-payment-001", "title": "支付系统", "author": "李四"},
      "requirements": [
        {"id": "REQ-1", "title": "在线支付", "description": "支持微信和支付宝"}
      ]
    }
  }'
```

## 8. 生产部署检查清单

- [ ] `LLM_PROVIDER` 和对应 API Key 环境变量已配置
- [ ] `UVICORN_RELOAD=false` 已设置
- [ ] `CORS_ORIGINS` 已限制为公司域名
- [ ] `LOG_LEVEL=WARNING` 或 `INFO`
- [ ] Redis 已配置为分布式锁和缓存后端
- [ ] 健康检查端点 `/api/v1/health` 已接入监控
- [ ] 前端已构建 (`npx vite build`)，`frontend/dist/` 存在

## 9. 运行测试

```powershell
python -m pytest tests/ -v
python -m ruff check src/
```

## 10. 常见问题

| 问题 | 解决方案 |
|------|---------|
| Agent 返回 `llm_used: false` | 未配置 LLM API Key，系统使用规则引擎回退。配置方法见第3节 |
| LLM 调用超时 | 调大 `LLM_TIMEOUT_SECONDS`（默认30s），或检查网络 |
| LLM 429 限流 | 系统自动重试（最多2次），如仍失败则降级到规则引擎 |
| 前端页面空白 | 确认已执行 `npx vite build`，检查 `frontend/dist/` 是否存在 |
| PRD 验证失败 | metadata.id 必须匹配格式 `PRD-{name}-{number}` |
| CORS 错误 | 设置 `CORS_ORIGINS` 环境变量包含前端域名 |
| 日志太详细 | 设置 `LOG_LEVEL=WARNING` |
