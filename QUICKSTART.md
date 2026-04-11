# AI-Driven R&D System 快速上手指南

> 5-10 分钟内从零开始运行本项目

---

## 1. 环境要求

| 依赖 | 最低版本 | 验证命令 |
|------|---------|---------|
| Python | 3.11+ | `python --version` |
| Node.js | 18+ | `node --version` |
| npm | 9+ | `npm --version` |

## 2. 一键启动

```powershell
# 进入项目目录
cd E:\AI_Generated_Projects\agent_dev

# 运行启动脚本（自动安装依赖、构建前端、运行测试、启动服务）
.\start.ps1
```

启动后访问：
- **前端仪表盘**: http://localhost:8000/
- **API 文档 (Swagger)**: http://localhost:8000/docs
- **健康检查**: http://localhost:8000/api/v1/health

## 3. 手动分步启动

如果一键脚本遇到问题，可手动执行：

```powershell
# Step 1: 安装 Python 依赖
pip install -e ".[infra,dev]"

# Step 2: 构建前端（可选，不构建也能用 API）
cd frontend
npm install
npx vite build
cd ..

# Step 3: 启动后端服务
python run_server.py
```

## 4. 项目架构概览

```
agent_dev/
├── src/                          # 后端核心代码
│   ├── api/                      # FastAPI 应用 & 依赖注入
│   │   ├── app.py                # 路由定义（所有 REST API 端点）
│   │   └── deps.py               # 依赖注入（MetricsCollector 等）
│   ├── agents/                   # AI Agent 模块
│   │   ├── base/                 # Agent 基类 & 上下文
│   │   ├── requirement/          # 需求分析 Agent
│   │   ├── codegen/              # 代码生成 Agent
│   │   ├── review/               # 代码审查 Agent
│   │   ├── testgen/              # 测试生成 Agent
│   │   └── collaboration/        # 协作 Agent
│   ├── workflow/                 # 工作流引擎
│   │   └── engine.py             # YAML 驱动的工作流编排
│   ├── metrics/                  # 指标 & 告警系统
│   │   ├── collector.py          # 事件收集器
│   │   ├── engine.py             # 指标计算引擎
│   │   └── alerting.py           # 告警管理 & 健康检查
│   ├── uds/                      # 统一文档规范 (UDS)
│   │   ├── models.py             # PRD/TDD/TCD 数据模型
│   │   └── validator/            # 文档验证器
│   ├── adapters/                 # 文档适配器
│   │   ├── markdown/             # Markdown → UDS
│   │   ├── confluence/           # Confluence → UDS
│   │   ├── jira/                 # Jira → UDS
│   │   └── office/               # Word/Excel → UDS
│   ├── collaboration/            # 多 Agent 协作
│   │   ├── conflict.py           # 冲突检测 & 解决
│   │   ├── handoff.py            # 任务交接
│   │   ├── merge.py              # 结果合并
│   │   ├── scheduler.py          # 协作调度
│   │   ├── notifier.py           # 事件通知
│   │   └── tenant.py             # 多租户隔离
│   ├── infra/                    # 基础设施
│   │   ├── auth.py               # 认证 & 权限
│   │   ├── lock.py               # 分布式锁
│   │   ├── events.py             # 事件总线
│   │   └── model_router.py       # LLM 路由
│   ├── rag/                      # RAG 知识库
│   │   └── pipeline.py           # 向量检索管线
│   └── mcp/                      # MCP 协议服务
│       └── server.py             # JSON-RPC 工具服务
├── frontend/                     # React 前端
│   ├── src/
│   │   ├── App.tsx               # 主应用
│   │   ├── api/                  # API 客户端
│   │   ├── components/           # UI 组件
│   │   └── hooks/                # 数据钩子
│   └── vite.config.ts            # Vite 配置
├── tests/                        # 测试套件 (506 个测试)
├── run_server.py                 # 服务器启动入口
├── start.ps1                     # 一键启动脚本
└── pyproject.toml                # Python 项目配置
```

## 5. 核心 API 速查

### 健康检查
```bash
GET  /api/v1/health
```

### 指标系统
```bash
GET  /api/v1/metrics/snapshot?period=day     # 指标快照
GET  /api/v1/metrics/trend?metric_path=efficiency.code_adoption_rate&periods=7
GET  /api/v1/metrics/events?event_type=AGENT_TASK_STARTED&limit=50
POST /api/v1/metrics/events                   # 记录事件
GET  /api/v1/metrics/event-counts             # 事件计数
```

### 告警系统
```bash
GET  /api/v1/alerts                           # 告警列表
GET  /api/v1/alerts/active                    # 活跃告警
GET  /api/v1/alerts/summary                   # 告警摘要
POST /api/v1/alerts/{id}/acknowledge          # 确认告警
POST /api/v1/alerts/{id}/resolve              # 解决告警
GET  /api/v1/alerts/rules                     # 告警规则
POST /api/v1/alerts/evaluate                  # 评估告警
```

### 文档管理
```bash
POST /api/v1/documents                        # 创建文档
GET  /api/v1/documents                        # 文档列表
GET  /api/v1/documents/{id}                   # 获取文档
POST /api/v1/documents/{id}/validate          # 验证文档
POST /api/v1/documents/adapt                  # 格式转换
```

### Agent 调用
```bash
POST /api/v1/agents/run                       # 运行 Agent
GET  /api/v1/agents/types                     # Agent 类型列表
```

### 工作流
```bash
POST /api/v1/workflows/run                    # 执行工作流
GET  /api/v1/workflows/templates              # 工作流模板
```

## 6. 快速体验示例

### 运行需求分析 Agent
```bash
curl -X POST http://localhost:8000/api/v1/agents/run \
  -H "Content-Type: application/json" \
  -d '{
    "agent_type": "requirement_analysis",
    "input_data": {
      "document_type": "PRD",
      "metadata": {"id": "PRD-001", "title": "用户登录", "author": "张三"},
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
      "metadata": {"id": "PRD-002", "title": "支付系统", "author": "李四"},
      "requirements": [
        {"id": "REQ-1", "title": "在线支付", "description": "支持微信和支付宝"}
      ]
    }
  }'
```

### 转换 Markdown 为 UDS 文档
```bash
curl -X POST http://localhost:8000/api/v1/documents/adapt \
  -H "Content-Type: application/json" \
  -d '{
    "source_format": "markdown",
    "content": "# 需求文档\n## 功能描述\n用户注册功能"
  }'
```

## 7. 运行测试

```powershell
# 运行全部测试
python -m pytest tests/ -v

# 运行特定模块测试
python -m pytest tests/metrics/ -v
python -m pytest tests/workflow/ -v

# 代码质量检查
python -m ruff check src/
```

## 8. 前端开发模式

```powershell
cd frontend
npm run dev
# 访问 http://localhost:3000（自动代理 API 到 8000）
```

## 9. Docker 部署

```powershell
docker-compose up -d
# 后端: http://localhost:8000
# Redis: localhost:6379
```

## 10. 常见问题

| 问题 | 解决方案 |
|------|---------|
| `pip install` 失败 | 确认 Python >= 3.11，尝试 `pip install --upgrade pip` |
| 前端页面空白 | 确认已执行 `npx vite build`，检查 `frontend/dist/` 是否存在 |
| API 返回 404 | 确认 URL 以 `/api/v1/` 开头，查看 http://localhost:8000/docs |
| 端口被占用 | 修改 `run_server.py` 中的端口号 |
| 测试失败 | 确认已安装 `pip install -e ".[dev]"` |
