from __future__ import annotations

import pytest

from src.agents.base import AgentContext, AgentResult, AgentStatus
from src.agents.collaboration import CollaborationAgent
from src.collaboration.conflict import Conflict, ConflictDetector, ConflictType, ResolutionStrategy
from src.collaboration.handoff import HandoffManager, HandoffPackage, HandoffStatus
from src.collaboration.scheduler import CollaborationMode, TimezoneAwareScheduler
from src.collaboration.notifier import NotificationChannel, NotificationRouter
from src.infra.lock import DistributedLockManager, LockMode


class TestCollaborationAgentCoordinateTask:
    def test_coordinate_task_no_conflicts(self):
        agent = CollaborationAgent()
        result = agent.run(
            {
                "action": "coordinate_task",
                "resource_type": "document",
                "resource_id": "doc-001",
                "assignees": ["agent-1", "agent-2"],
                "from_tz": "UTC+8",
                "to_tz": "UTC+1",
            },
            AgentContext(),
        )
        assert result.success
        assert "collaboration_mode" in result.output

    def test_coordinate_task_with_timezone_scheduling(self):
        agent = CollaborationAgent()
        result = agent.run(
            {
                "action": "coordinate_task",
                "resource_type": "document",
                "resource_id": "doc-002",
                "from_tz": "UTC+8",
                "to_tz": "UTC-5",
            },
            AgentContext(),
        )
        assert result.success
        assert result.output["collaboration_mode"] in ("sync", "async")

    def test_unknown_action(self):
        agent = CollaborationAgent()
        result = agent.run({"action": "unknown"}, AgentContext())
        assert not result.success
        assert "Unknown action" in result.errors[0]

    def test_invalid_input_type(self):
        agent = CollaborationAgent()
        result = agent.run("not a dict", AgentContext())
        assert not result.success


class TestCollaborationAgentHandoff:
    def test_create_handoff(self):
        agent = CollaborationAgent()
        result = agent.run(
            {
                "action": "create_handoff",
                "task_id": "task-001",
                "from": "agent-a",
                "from_region": "ap-east",
                "from_tz": "UTC+8",
                "to": "agent-b",
                "to_region": "eu-west",
                "to_tz": "UTC+1",
                "artifacts": {"prd": "PRD-001@v3"},
                "context_snapshot": {"reasoning": "analyzed requirements"},
                "open_questions": ["Should we support OAuth?"],
                "assumptions": ["Users have email"],
                "decisions_made": ["Use microservice"],
            },
            AgentContext(),
        )
        assert result.success
        assert "handoff_id" in result.output
        assert result.output["status"] == "pending"

    def test_accept_handoff(self):
        agent = CollaborationAgent()
        create_result = agent.run(
            {
                "action": "create_handoff",
                "task_id": "task-002",
                "from": "agent-a",
                "from_region": "ap-east",
                "from_tz": "UTC+8",
                "to": "agent-b",
                "to_region": "eu-west",
                "to_tz": "UTC+1",
            },
            AgentContext(),
        )
        handoff_id = create_result.output["handoff_id"]

        accept_result = agent.run(
            {
                "action": "accept_handoff",
                "handoff_id": handoff_id,
                "accepted_by": "agent-b",
                "feedback": "Context received, starting work",
            },
            AgentContext(),
        )
        assert accept_result.success
        assert accept_result.output["status"] == "accepted"

    def test_accept_nonexistent_handoff(self):
        agent = CollaborationAgent()
        result = agent.run(
            {
                "action": "accept_handoff",
                "handoff_id": "nonexistent-id",
                "accepted_by": "agent-b",
            },
            AgentContext(),
        )
        assert not result.success

    def test_handoff_with_full_context(self):
        agent = CollaborationAgent()
        result = agent.run(
            {
                "action": "create_handoff",
                "task_id": "task-003",
                "from": "requirement_agent",
                "from_region": "ap-east",
                "from_tz": "UTC+8",
                "to": "codegen_agent",
                "to_region": "us-west",
                "to_tz": "UTC-8",
                "artifacts": {
                    "prd": "PRD-user-mgmt-001@v3",
                    "spec": "SPEC-user-mgmt-001@v2",
                },
                "context_snapshot": {
                    "reasoning_chain": "Analyzed 4 requirements, detected 2 ambiguities",
                    "decisions_made": ["Use microservice", "PostgreSQL for storage"],
                    "open_questions": ["OAuth support?"],
                    "assumptions": ["All users have email"],
                },
            },
            AgentContext(),
        )
        assert result.success


class TestCollaborationAgentConflictResolution:
    def test_resolve_write_write_conflict(self):
        agent = CollaborationAgent()
        result = agent.run(
            {
                "action": "resolve_conflict",
                "conflict_type": "write_write",
                "resource_type": "document",
                "resource_id": "doc-conflict-1",
                "their_holder": "agent-a",
                "our_holder": "agent-b",
            },
            AgentContext(),
        )
        assert result.success
        assert "strategy" in result.output
        assert "action" in result.output


class TestCollaborationAgentLockManagement:
    def test_acquire_lock(self):
        agent = CollaborationAgent()
        result = agent.run(
            {
                "action": "acquire_lock",
                "resource_type": "document",
                "resource_id": "doc-lock-001",
                "requester": "agent-a",
                "mode": "exclusive",
            },
            AgentContext(),
        )
        assert result.success
        assert result.output["success"] is True
        assert result.output["lock_id"] != ""

    def test_lock_conflict(self):
        agent = CollaborationAgent()
        lock1 = agent.run(
            {
                "action": "acquire_lock",
                "resource_type": "document",
                "resource_id": "doc-lock-002",
                "requester": "agent-a",
                "mode": "exclusive",
            },
            AgentContext(),
        )
        assert lock1.success

        lock2 = agent.run(
            {
                "action": "acquire_lock",
                "resource_type": "document",
                "resource_id": "doc-lock-002",
                "requester": "agent-b",
                "mode": "exclusive",
            },
            AgentContext(),
        )
        assert not lock2.success
        assert lock2.output["conflict_with"] == "agent-a"

    def test_release_lock(self):
        agent = CollaborationAgent()
        acquire = agent.run(
            {
                "action": "acquire_lock",
                "resource_type": "document",
                "resource_id": "doc-lock-003",
                "requester": "agent-a",
            },
            AgentContext(),
        )
        lock_id = acquire.output["lock_id"]

        release = agent.run(
            {
                "action": "release_lock",
                "lock_id": lock_id,
                "requester": "agent-a",
            },
            AgentContext(),
        )
        assert release.success
        assert release.output["released"] is True

    def test_release_lock_wrong_requester(self):
        agent = CollaborationAgent()
        acquire = agent.run(
            {
                "action": "acquire_lock",
                "resource_type": "document",
                "resource_id": "doc-lock-004",
                "requester": "agent-a",
            },
            AgentContext(),
        )
        lock_id = acquire.output["lock_id"]

        release = agent.run(
            {
                "action": "release_lock",
                "lock_id": lock_id,
                "requester": "agent-b",
            },
            AgentContext(),
        )
        assert not release.success


class TestCollaborationAgentTools:
    def test_all_tools_registered(self):
        agent = CollaborationAgent()
        tools = agent.tools.list_tools()
        assert "check_availability" in tools
        assert "schedule_handoff" in tools
        assert "detect_conflicts" in tools
        assert "create_handoff" in tools
        assert "acquire_lock" in tools
        assert "release_lock" in tools
        assert "read_document" in tools

    def test_check_availability_tool(self):
        agent = CollaborationAgent()
        result = agent.tools.execute("check_availability", agent_or_user="agent-1")
        assert result["available"] is True

    def test_schedule_handoff_tool(self):
        agent = CollaborationAgent()
        result = agent.tools.execute("schedule_handoff", from_tz="UTC+8", to_tz="UTC-5")
        assert "mode" in result
        assert "message" in result

    def test_detect_conflicts_tool(self):
        agent = CollaborationAgent()
        result = agent.tools.execute("detect_conflicts", resource_type="document", resource_id="doc-1")
        assert "conflicts" in result

    def test_acquire_lock_tool(self):
        agent = CollaborationAgent()
        result = agent.tools.execute("acquire_lock", resource_type="document", resource_id="doc-1", requester="agent-a")
        assert "success" in result
        assert "lock_id" in result

    def test_release_lock_tool(self):
        agent = CollaborationAgent()
        acquire = agent.tools.execute("acquire_lock", resource_type="document", resource_id="doc-r1", requester="agent-a")
        result = agent.tools.execute("release_lock", lock_id=acquire["lock_id"], requester="agent-a")
        assert result["released"] is True


class TestCollaborationAgentWithInjectedDeps:
    def test_custom_lock_manager(self):
        lock_mgr = DistributedLockManager()
        agent = CollaborationAgent(lock_manager=lock_mgr)
        result = agent.run(
            {
                "action": "acquire_lock",
                "resource_type": "document",
                "resource_id": "custom-lock-001",
                "requester": "agent-a",
            },
            AgentContext(),
        )
        assert result.success

    def test_custom_handoff_manager(self):
        handoff_mgr = HandoffManager()
        agent = CollaborationAgent(handoff_manager=handoff_mgr)
        result = agent.run(
            {
                "action": "create_handoff",
                "task_id": "task-custom",
                "from": "agent-a",
                "from_region": "ap-east",
                "from_tz": "UTC+8",
                "to": "agent-b",
                "to_region": "eu-west",
                "to_tz": "UTC+1",
            },
            AgentContext(),
        )
        assert result.success

    def test_custom_conflict_detector(self):
        detector = ConflictDetector()
        agent = CollaborationAgent(conflict_detector=detector)
        result = agent.run(
            {
                "action": "resolve_conflict",
                "conflict_type": "write_write",
                "resource_type": "document",
                "resource_id": "doc-1",
                "their_holder": "a",
                "our_holder": "b",
            },
            AgentContext(),
        )
        assert result.success

    def test_custom_scheduler(self):
        scheduler = TimezoneAwareScheduler()
        agent = CollaborationAgent(scheduler=scheduler)
        result = agent.run(
            {
                "action": "coordinate_task",
                "resource_type": "document",
                "resource_id": "doc-1",
                "from_tz": "UTC+8",
                "to_tz": "UTC-5",
            },
            AgentContext(),
        )
        assert result.success

    def test_custom_notifier(self):
        notifier = NotificationRouter()
        agent = CollaborationAgent(notifier=notifier)
        result = agent.run(
            {
                "action": "create_handoff",
                "task_id": "task-notify",
                "from": "agent-a",
                "from_region": "ap-east",
                "from_tz": "UTC+8",
                "to": "agent-b",
                "to_region": "eu-west",
                "to_tz": "UTC+1",
            },
            AgentContext(),
        )
        assert result.success


class TestCollaborationAgentStatus:
    def test_agent_status_after_success(self):
        agent = CollaborationAgent()
        result = agent.run(
            {
                "action": "acquire_lock",
                "resource_type": "document",
                "resource_id": "doc-status",
                "requester": "agent-a",
            },
            AgentContext(),
        )
        assert agent.status == AgentStatus.COMPLETED

    def test_agent_status_after_failure(self):
        agent = CollaborationAgent()
        result = agent.run({"action": "unknown"}, AgentContext())
        assert agent.status == AgentStatus.FAILED

    def test_result_contains_agent_metadata(self):
        agent = CollaborationAgent()
        ctx = AgentContext(workflow_id="wf-001", region="ap-east")
        result = agent.run(
            {
                "action": "coordinate_task",
                "resource_type": "document",
                "resource_id": "doc-meta",
            },
            ctx,
        )
        assert result.agent_type == "collaboration"
        assert result.task_id == ctx.task_id
