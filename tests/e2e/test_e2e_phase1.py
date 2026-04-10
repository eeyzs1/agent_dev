import json
import time

from src.adapters.markdown import MarkdownAdapter
from src.adapters.jira import JiraAdapter
from src.adapters.enhancer import EnhancerAdapter
from src.uds.models import PRDDocument, TDDDocument, TCDDocument, parse_uds_document
from src.uds.validator import UDSValidator
from src.infra.lock import DistributedLockManager, LockMode
from src.infra.events import EventBus, Event, EventSeverity
from src.infra.model_router import ModelRouter, TaskType, DataSensitivity
from src.infra.auth import AuthService, User, Role
from src.collaboration.conflict import ConflictDetector, ConflictType
from src.collaboration.merge import ThreeWayMerger
from src.collaboration.handoff import HandoffManager, HandoffPackage, HandoffStatus
from src.collaboration.scheduler import TimezoneAwareScheduler, CollaborationMode
from src.collaboration.notifier import NotificationRouter, NotificationChannel
from src.collaboration.tenant import TenantManager, Tenant, TenantIsolationLevel


SAMPLE_PRD = """# 用户管理系统需求

## 背景

### 业务背景
公司需要统一的用户管理平台，支持多租户和权限管理。

### 用户场景
管理员需要创建、编辑、删除用户，并分配角色和权限。

### 痛点
当前用户管理分散在各系统，无法统一管控。

## 需求

- 管理员可以创建用户
  - 必须填写用户名和邮箱
  - 密码需满足复杂度要求
- 管理员可以编辑用户信息
  - 支持修改邮箱和角色
- 管理员可以删除用户
  - 删除前需确认
  - 软删除，数据保留30天
- 管理员可以分配角色
  - 支持批量分配
  - 角色变更需审计日志

## 数据模型

| 字段 | 类型 | 必填 | 描述 |
|------|------|------|------|
| user_id | string | true | 用户唯一标识 |
| username | string | true | 用户名 |
| email | string | true | 邮箱地址 |
| role | string | true | 角色 |
| status | string | true | 状态 |

## API

POST /api/v1/users
GET /api/v1/users/{id}
PUT /api/v1/users/{id}
DELETE /api/v1/users/{id}
"""

SAMPLE_TDD = """# 用户管理系统技术方案

## 架构模式
微服务架构

## 技术决策

- 使用JWT进行认证
- 使用RBAC进行权限控制
- 使用PostgreSQL存储用户数据

## 实现计划

### 第一阶段
- 搭建用户服务
- 实现CRUD接口

### 第二阶段
- 实现角色权限管理
- 添加审计日志

## 风险

| 风险 | 概率 | 影响 | 缓解措施 |
|------|------|------|---------|
| 数据库性能瓶颈 | medium | high | 读写分离 |
| JWT密钥泄露 | low | high | 定期轮换密钥 |
"""


class TestE2EDocumentPipeline:
    def test_full_prd_pipeline(self):
        adapter = MarkdownAdapter()
        validator = UDSValidator()
        enhancer = EnhancerAdapter()

        doc, result = adapter.adapt(SAMPLE_PRD)
        assert result.is_valid, f"Validation failed: {result.errors}"
        assert isinstance(doc, PRDDocument)
        assert len(doc.requirements) > 0
        assert len(doc.data_models) > 0
        assert len(doc.api_contracts) > 0

        enhanced = enhancer.enhance(doc)
        for req in enhanced.requirements:
            assert len(req.acceptance_criteria) > 0

        yaml_str = enhanced.model_dump_json()
        restored = parse_uds_document(json.loads(yaml_str))
        assert isinstance(restored, PRDDocument)
        assert len(restored.requirements) == len(enhanced.requirements)

    def test_full_tdd_pipeline(self):
        adapter = MarkdownAdapter()
        enhancer = EnhancerAdapter()

        doc, result = adapter.adapt(SAMPLE_TDD)
        assert result.is_valid
        assert isinstance(doc, TDDDocument)

        enhanced = enhancer.enhance(doc)
        for decision in enhanced.tech_decisions:
            assert decision.rationale != ""

    def test_jira_to_prd_pipeline(self):
        jira_adapter = JiraAdapter()
        jira_data = json.dumps({
            "issues": [
                {
                    "key": "PROJ-1",
                    "fields": {
                        "summary": "Implement user CRUD",
                        "description": "Create, read, update, delete users",
                        "status": {"name": "In Progress"},
                        "priority": {"name": "High"},
                        "issuetype": {"name": "Story"},
                    },
                },
                {
                    "key": "PROJ-2",
                    "fields": {
                        "summary": "Add role management",
                        "description": "Implement RBAC",
                        "status": {"name": "To Do"},
                        "priority": {"name": "Medium"},
                        "issuetype": {"name": "Story"},
                    },
                },
            ]
        })

        doc, result = jira_adapter.adapt(jira_data)
        assert result.is_valid
        assert isinstance(doc, PRDDocument)
        assert len(doc.requirements) == 2


class TestE2ECollaborationPipeline:
    def test_async_handoff_pipeline(self):
        lock_mgr = DistributedLockManager()
        event_bus = EventBus()
        handoff_mgr = HandoffManager()
        scheduler = TimezoneAwareScheduler()
        notifier = NotificationRouter()

        events_received: list[Event] = []
        event_bus.subscribe("HandoffInitiated", lambda e: events_received.append(e))

        lock_result = lock_mgr.acquire_lock(
            resource_type="document",
            resource_id="PRD-user-mgmt-001",
            requester="requirement_analysis_agent",
            mode=LockMode.EXCLUSIVE,
        )
        assert lock_result.success

        schedule = scheduler.schedule_handoff("UTC+8", "UTC-5")
        assert schedule.mode in (CollaborationMode.SYNC, CollaborationMode.ASYNC)

        pkg = HandoffPackage(
            task_id="task-user-mgmt",
            from_agent_or_user="requirement_analysis_agent",
            from_region="ap-east",
            from_timezone="UTC+8",
            to_agent_or_user="code_generation_agent",
            to_region="us-east",
            to_timezone="UTC-5",
            artifacts={"prd": "PRD-user-mgmt-001@v3"},
            context_snapshot={
                "reasoning_chain": "Analyzed 4 requirements...",
                "decisions_made": ["Use microservice architecture"],
                "open_questions": ["Should we support OAuth?"],
            },
        )
        handoff_mgr.create_handoff(pkg)

        event_bus.publish(event_bus.create_event(
            event_type="HandoffInitiated",
            source="requirement_analysis_agent",
            payload={"handoff_id": pkg.id, "task_id": pkg.task_id},
        ))

        assert len(events_received) == 1

        notifier.send_to_channels(
            recipient="code_generation_agent",
            channels=[NotificationChannel.IN_APP, NotificationChannel.SLACK],
            subject="New handoff: task-user-mgmt",
            body=f"Handoff {pkg.id} from requirement_analysis_agent",
        )

        accepted = handoff_mgr.accept_handoff(pkg.id, "code_generation_agent", "Context received")
        assert accepted is not None
        assert accepted.status == HandoffStatus.ACCEPTED

        lock_mgr.release_lock(lock_result.lock_id, "requirement_analysis_agent")

    def test_conflict_resolution_pipeline(self):
        conflict_detector = ConflictDetector()
        merger = ThreeWayMerger()
        event_bus = EventBus()

        base = "line1\nline2\nline3\nline4\n"
        theirs = "line1\ntheirs-edit\nline3\nline4\n"
        ours = "line1\nline2\nline3\nours-edit\n"

        merge_result = merger.merge(base, theirs, ours)
        assert merge_result.success or merge_result.has_conflicts

        if merge_result.has_conflicts:
            conflict = Conflict(
                conflict_type=ConflictType.WRITE_WRITE,
                resource_type="document",
                resource_id="doc-conflict-1",
                their_holder="agent-a",
                our_holder="agent-b",
            )
            resolution = conflict_detector.resolve(conflict)
            assert resolution.strategy in (
                "manual", "human_wins", "priority_queue", "last_write_wins", "auto_merged",
            )

    def test_auth_and_rbac_pipeline(self):
        auth = AuthService()
        tenant_mgr = TenantManager()

        admin = User(
            user_id="admin-1",
            username="admin",
            roles=[Role.PROJECT_ADMIN],
            region="ap-east",
        )
        developer = User(
            user_id="dev-1",
            username="developer",
            roles=[Role.DEVELOPER],
            region="ap-east",
        )
        auth.register_user(admin)
        auth.register_user(developer)

        tenant = Tenant(name="Project Alpha", region="ap-east")
        tenant_mgr.create_tenant(tenant)
        tenant_mgr.assign_resource("document", "PRD-alpha-001", tenant.id)

        admin_auth = auth.authenticate("admin", "pass")
        assert admin_auth.is_authenticated
        assert auth.check_permission(admin_auth.token, "configure_workflows")

        dev_auth = auth.authenticate("developer", "pass")
        assert dev_auth.is_authenticated
        assert auth.check_permission(dev_auth.token, "use_agents")
        assert not auth.check_permission(dev_auth.token, "manage_users")

    def test_model_routing_pipeline(self):
        router = ModelRouter()

        low_sens_code = router.route(TaskType.CODE_GENERATION, DataSensitivity.LOW)
        assert low_sens_code.model == "claude-3.5-sonnet"
        assert low_sens_code.deployment.value == "cloud"

        high_sens_code = router.route(TaskType.CODE_GENERATION, DataSensitivity.HIGH)
        assert high_sens_code.model == "deepseek-coder-v2"
        assert high_sens_code.deployment.value == "private"

        doc_task = router.route(TaskType.REQUIREMENT_ANALYSIS, DataSensitivity.LOW)
        assert doc_task.model == "claude-3.5-sonnet"

    def test_tenant_isolation_pipeline(self):
        tenant_mgr = TenantManager()

        team_a = Tenant(name="Team A", isolation_level=TenantIsolationLevel.PROJECT)
        team_b = Tenant(name="Team B", isolation_level=TenantIsolationLevel.PROJECT)
        tenant_mgr.create_tenant(team_a)
        tenant_mgr.create_tenant(team_b)

        tenant_mgr.assign_resource("document", "doc-a-1", team_a.id)
        tenant_mgr.assign_resource("document", "doc-b-1", team_b.id)

        assert tenant_mgr.check_access(team_a.id, "document", "doc-a-1")
        assert not tenant_mgr.check_access(team_b.id, "document", "doc-a-1")
        assert tenant_mgr.check_access(team_a.id, "document", "unassigned-doc")


class TestE2EEventDrivenPipeline:
    def test_event_chain_across_agents(self):
        event_bus = EventBus()
        event_log: list[str] = []

        event_bus.subscribe("AgentTaskStarted", lambda e: event_log.append(f"started:{e.payload.get('agent', '')}"))
        event_bus.subscribe("AgentTaskCompleted", lambda e: event_log.append(f"completed:{e.payload.get('agent', '')}"))
        event_bus.subscribe("*", lambda e: event_log.append(f"wildcard:{e.event_type}"))

        event_bus.publish(event_bus.create_event(
            event_type="AgentTaskStarted",
            source="orchestrator",
            payload={"agent": "requirement_analysis", "task_id": "task-1"},
        ))

        event_bus.publish(event_bus.create_event(
            event_type="AgentTaskCompleted",
            source="requirement_analysis_agent",
            payload={"agent": "requirement_analysis", "task_id": "task-1"},
        ))

        assert "started:requirement_analysis" in event_log
        assert "completed:requirement_analysis" in event_log
        assert event_log.count("wildcard:AgentTaskStarted") == 1
        assert event_log.count("wildcard:AgentTaskCompleted") == 1

    def test_lock_events_integration(self):
        lock_mgr = DistributedLockManager()
        event_bus = EventBus()
        lock_events: list[Event] = []

        event_bus.subscribe("LockAcquired", lambda e: lock_events.append(e))
        event_bus.subscribe("LockReleased", lambda e: lock_events.append(e))

        result = lock_mgr.acquire_lock(
            resource_type="code_module",
            resource_id="module-auth",
            requester="codegen-agent-1",
        )
        assert result.success

        event_bus.publish(event_bus.create_event(
            event_type="LockAcquired",
            source="codegen-agent-1",
            payload={"resource": "code_module:module-auth"},
        ))

        lock_mgr.release_lock(result.lock_id, "codegen-agent-1")

        event_bus.publish(event_bus.create_event(
            event_type="LockReleased",
            source="codegen-agent-1",
            payload={"resource": "code_module:module-auth"},
        ))

        assert len(lock_events) == 2
        assert lock_events[0].event_type == "LockAcquired"
        assert lock_events[1].event_type == "LockReleased"
