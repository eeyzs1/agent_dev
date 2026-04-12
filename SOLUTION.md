# AI 驱动研发体系 — 技术方案书

> 版本：2.0 | 日期：2026-04-12
> 架构范式：Orchestrator-Worker（基于 Anthropic 多Agent系统指南）

---

## 一、问题本质

### 一句话卡点

**多团队文档格式不统一，AI 无法统一理解并驱动研发流程。**

### 根因

不是"AI 不够聪明"，而是"文档不可被 AI 理解"。AI 再强，面对格式混乱的 Confluence/Jira/Markdown/Word，也无法提取结构化语义。

### 解决路径

```
异构文档 → 适配器 → UDS(统一语义) → AI理解 → 驱动研发
```

UDS 是解的核心，不是 Agent。

---

## 二、架构设计

### 2.1 为什么不用多Agent？

Anthropic 博客的核心结论：

> **多Agent适用于开放式探索（研究、调查）。结构化流水线用单Agent+工具。**

研发流程（需求→设计→代码→测试→审查）是**结构化流水线**，不是开放式探索。用5个对等Agent+YAML编排是架构选型错误：

| 多Agent方案的问题 | 为什么是问题 |
|-------------------|-------------|
| Agent间需要协调 | 增加了不必要的复杂度 |
| YAML工作流是静态的 | 无法根据输入动态调整步骤 |
| UDS文档在Agent间断裂 | 每个Agent独立运行，上下文丢失 |
| 调试困难 | 一个步骤失败，整个链路难以追踪 |

### 2.2 正确架构：Orchestrator-Worker

```
┌─────────────────────────────────────────────────┐
│              OrchestratorAgent                   │
│                                                  │
│  用户请求 → LLM规划 → 调用工具 → 收集结果 → 返回  │
│                                                  │
│  工具（Worker）:                                  │
│  ├─ adapt_document: 异构格式 → UDS              │
│  ├─ analyze_requirements: PRD → 分析报告         │
│  ├─ generate_code: 需求/设计 → 代码              │
│  ├─ generate_tests: 代码+需求 → 测试             │
│  ├─ review_code: 代码 → 审查报告                 │
│  └─ validate_document: UDS校验                   │
│                                                  │
│  上下文在工具间自然流动:                           │
│  adapt_result → analysis_result → code_result    │
│  → test_result → review_result                   │
└─────────────────────────────────────────────────┘
```

**为什么这样设计？**

1. **一个入口** — 用户不需要知道该调哪个Agent，Orchestrator自动规划
2. **上下文流动** — 上一步的输出自动成为下一步的输入，UDS文档在管道中自然传递
3. **LLM做规划** — 有LLM时，Orchestrator用LLM决定调用哪些工具、什么顺序；无LLM时，用默认流水线
4. **可观测** — 每一步的耗时、是否使用LLM、结果状态都有记录

### 2.3 双模式引擎

**为什么需要双模式？** 因为现实是：开发阶段可能没有LLM API Key，LLM服务可能宕机。

```
Orchestrator收到请求
    ↓
有LLM？──是──→ LLM规划步骤 → 执行 → LLM增强结果
    │
    否
    ↓
默认流水线 → 规则引擎执行每一步
```

每个Worker内部也是双模式：
- LLM可用：LLM生成（高质量）
- LLM不可用：规则/模板回退（保底可用）

**关键指标**：每次运行记录 `llm_used`，可追踪LLM采纳率。

### 2.4 UDS 统一文档规范

**为什么UDS是核心？** 因为它解决了"文档不可被AI理解"的根因。

```
产品团队 (Confluence)  ──┐
开发团队 (Markdown)    ──┤── 适配器 ──→ UDS (PRD/TDD/TCD) ──→ Orchestrator消费
测试团队 (Jira)        ──┤
管理层   (Word/Excel)  ──┘
```

| 类型 | 用途 | ID格式 |
|------|------|--------|
| PRD | 需求定义 | `PRD-{name}-{number}` |
| TDD | 技术方案 | `TDD-{name}-{number}` |
| TCD | 测试用例 | `TCD-{name}-{number}` |

### 2.5 流水线模板

| pipeline参数 | 步骤 | 适用场景 |
|-------------|------|---------|
| `requirement` | 分析需求 | 只需分析 |
| `code_gen` | 分析 → 代码 → 测试 | 生成代码 |
| `full` (默认) | 分析 → 代码 → 测试 → 审查 | 端到端 |

---

## 三、API 设计

### 3.1 核心入口（推荐）

```bash
POST /api/v1/pipeline/run
{
  "document_type": "PRD",
  "metadata": {"id": "PRD-login-001", "title": "用户登录", "author": "张三"},
  "requirements": [{"id": "REQ-1", "title": "登录", "description": "支持邮箱登录"}],
  "pipeline": "full",
  "source_format": "markdown",  # 可选，有content时自动适配
  "content": "# 需求文档\n..."     # 可选，原始文档内容
}
```

返回：
```json
{
  "success": true,
  "llm_used": false,
  "duration_seconds": 0.05,
  "output": {
    "request_id": "pipe-a1b2c3d4",
    "status": "completed",
    "steps": [
      {"tool": "analyze_requirements", "status": "completed", "llm_used": false, "duration_seconds": 0.01},
      {"tool": "generate_code", "status": "completed", "llm_used": false, "duration_seconds": 0.02},
      {"tool": "generate_tests", "status": "completed", "llm_used": false, "duration_seconds": 0.01},
      {"tool": "review_code", "status": "completed", "llm_used": false, "duration_seconds": 0.01}
    ],
    "summary": "Pipeline pipe-a1b2c3d4: 4/4 steps completed\n  ✓ analyze_requirements [规则] (0.01s)\n  ✓ generate_code [规则] (0.02s)\n  ✓ generate_tests [规则] (0.01s)\n  ✓ review_code [规则] (0.01s)\n规则回退模式，总耗时 0.05s"
  }
}
```

### 3.2 单Agent入口（兼容）

```bash
POST /api/v1/agents/run
{"agent_type": "requirement_analysis", "input_data": {...}}
```

### 3.3 LLM 配置

```bash
GET  /api/v1/llm/status       # 状态+调用统计
POST /api/v1/llm/configure    # 动态配置
```

---

## 四、LLM 接入方案

### 4.1 供应商

| 供应商 | 默认模型 | 成本 | 推荐 |
|--------|---------|------|------|
| Anthropic | claude-sonnet-4-20250514 | 中 | ★ 全场景 |
| OpenAI | gpt-4o | 中高 | 全场景 |
| DeepSeek | deepseek-chat | 低 | 代码生成 |

### 4.2 配置

```bash
# 环境变量（生产推荐）
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-xxx

# API动态配置
POST /api/v1/llm/configure {"provider":"anthropic","api_key":"sk-ant-xxx"}
```

### 4.3 降级策略

```
LLM调用 → 超时(30s) → 重试(指数退避,最多2次) → 降级到规则引擎
         → 429限流 → 等待重试 → 降级
         → 5xx   → 重试 → 降级
         → 无Key  → 直接降级
```

### 4.4 成本控制

- 每次运行记录 `input_tokens` / `output_tokens`
- `/api/v1/llm/status` 返回累计调用统计
- 告警：日消耗超阈值触发

---

## 五、部署方案

### 5.1 开发环境

```bash
pip install -e ".[infra,dev]"
python run_server.py
# http://localhost:8000/
```

### 5.2 生产环境

```
Nginx → FastAPI(uvicorn, workers=4) → Redis(锁/缓存)
                                   → PostgreSQL(持久化)
```

### 5.3 环境变量

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `LLM_PROVIDER` | anthropic | LLM供应商 |
| `ANTHROPIC_API_KEY` | 空 | Claude API Key |
| `LLM_TIMEOUT_SECONDS` | 30 | 超时 |
| `LLM_MAX_RETRIES` | 2 | 重试次数 |
| `LOG_LEVEL` | INFO | 日志级别 |
| `UVICORN_RELOAD` | true | 热重载(生产false) |
| `UVICORN_WORKERS` | 1 | 进程数 |
| `CORS_ORIGINS` | localhost:3000,localhost:5173 | CORS白名单 |

### 5.4 生产检查清单

- [ ] LLM API Key 已配置
- [ ] `UVICORN_RELOAD=false`
- [ ] `CORS_ORIGINS` 限制为公司域名
- [ ] Redis 已配置
- [ ] 健康检查 `/api/v1/health` 接入监控

---

## 六、安全方案

| 措施 | 说明 |
|------|------|
| API Key 环境变量注入 | 不写入代码 |
| 动态配置不持久化 | 重启后需重新配置 |
| UDS Pydantic校验 | 防止注入 |
| LLM敏感数据路由 | HIGH敏感度路由到私有模型 |
| CORS白名单 | 生产限制为公司域名 |
| RBAC权限 | `src/infra/auth.py` |

---

## 七、度量体系

### 核心指标

| 指标 | 目标 | 数据来源 |
|------|------|---------|
| 需求→代码耗时 | < 4h | pipeline duration |
| 代码采纳率 | > 60% | review + git diff |
| LLM采纳率 | > 80% | llm_used 统计 |
| UDS文档覆盖率 | > 80% | adapt_document 统计 |

### 告警规则

| 规则 | 条件 | 级别 |
|------|------|------|
| 代码质量下降 | review_score < 5.0 | warning |
| LLM失败率 | 1h内 > 20% | critical |
| Token异常 | 日消耗 > 3倍日常 | warning |

---

## 八、推广路径

### Phase 1: 验证期（2周）— 1个创新项目

- [x] Orchestrator + 6个工具
- [x] UDS适配器（Markdown/Confluence/Jira/Office）
- [x] 双模式引擎（LLM+规则回退）
- [x] 完整API + 前端Dashboard
- [ ] 接入真实LLM API Key验证
- [ ] 在1个真实需求上跑通 full pipeline

### Phase 2: 试点期（4周）— 1个团队日常使用

- [ ] 对接公司 Confluence/Jira API
- [ ] 配置公司LLM账号
- [ ] 建立基线度量
- [ ] 每周回顾，优化prompt

### Phase 3: 推广期（8周）— 全公司

- [ ] 生产部署（PostgreSQL + Redis + Nginx）
- [ ] 多租户隔离
- [ ] 培训 & 工作坊

---

## 九、关键设计决策

| 决策 | 为什么 |
|------|--------|
| Orchestrator-Worker而非多Agent | 研发流水线是结构化的，不是开放式探索。Anthropic博客明确：结构化任务用单Agent+工具 |
| 双模式引擎（LLM+规则回退） | 现实：开发阶段可能无Key，LLM可能宕机。回退保证系统始终可用 |
| UDS作为统一接口 | 核心卡点是"文档不可被AI理解"，UDS解决根因 |
| Pipeline API作为主入口 | 用户不需要知道该调哪个Agent，一个入口搞定 |
| 工具间上下文自动传递 | 上一步输出→下一步输入，UDS文档在管道中自然流动 |
| 每步记录llm_used | 追踪LLM采纳率，度量AI真实价值 |

---

## 十、风险

| 风险 | 缓解 |
|------|------|
| LLM输出不稳定 | 规则回退 + 低temperature + 输出校验 |
| LLM成本超预期 | Token监控 + 告警 + 按任务路由模型 |
| UDS适配器覆盖不全 | 优先Markdown/Confluence，其余逐步 |
| 团队抵触 | 先证明价值（效率数据），再推广 |
