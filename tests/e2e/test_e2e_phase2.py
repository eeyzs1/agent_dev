from __future__ import annotations

import json
import threading

import pytest

from src.agents.base import AgentContext, AgentResult, AgentStatus
from src.agents.requirement import RequirementAnalysisAgent, RequirementSpec
from src.agents.codegen import CodeGenerationAgent, CodeOutput
from src.agents.testgen import TestGenerationAgent, TestOutput
from src.agents.review import CodeReviewAgent, ReviewResult
from src.agents.collaboration import CollaborationAgent
from src.collaboration.conflict import ConflictDetector, ConflictType
from src.collaboration.handoff import HandoffManager, HandoffPackage, HandoffStatus
from src.collaboration.scheduler import TimezoneAwareScheduler, CollaborationMode
from src.collaboration.notifier import NotificationRouter, NotificationChannel
from src.infra.lock import DistributedLockManager, LockMode
from src.infra.events import EventBus, Event
from src.uds.models import (
    AcceptanceCriterion,
    Architecture,
    Background,
    Component,
    DataModel,
    DataModelField,
    Effort,
    PRDDocument,
    PRDMetadata,
    Priority,
    Requirement,
    RequirementType,
    TDDDocument,
    TDDMetadata,
)


def _make_prd() -> PRDDocument:
    return PRDDocument(
        metadata=PRDMetadata(id="PRD-e2e-001", title="E2E Test PRD", author="e2e-tester"),
        background=Background(
            business_context="E2E test business context",
            user_scenario="E2E test user scenario",
            current_pain_points="Manual testing is slow",
        ),
        requirements=[
            Requirement(
                id="REQ-1",
                title="User registration",
                type=RequirementType.FUNCTIONAL,
                description="Users can register with email and password",
                acceptance_criteria=[
                    AcceptanceCriterion(criterion="Registration succeeds with valid data"),
                    AcceptanceCriterion(criterion="Validation error on invalid email"),
                ],
                estimated_effort=Effort.M,
            ),
            Requirement(
                id="REQ-2",
                title="User authentication",
                type=RequirementType.FUNCTIONAL,
                description="Users should be able to log in securely",
                acceptance_criteria=[
                    AcceptanceCriterion(criterion="Login succeeds with correct credentials"),
                ],
                estimated_effort=Effort.L,
            ),
            Requirement(
                id="REQ-3",
                title="Performance",
                type=RequirementType.NON_FUNCTIONAL,
                description="System must be fast and efficient",
                estimated_effort=Effort.S,
            ),
        ],
        data_models=[
            DataModel(name="User", fields=[
                DataModelField(name="id", type="str"),
                DataModelField(name="email", type="str"),
                DataModelField(name="password_hash", type="str"),
            ]),
        ],
        api_contracts=[],
    )


def _make_tdd() -> TDDDocument:
    return TDDDocument(
        metadata=TDDMetadata(id="TDD-e2e-001", title="E2E Test TDD", author="e2e-tester"),
        architecture=Architecture(
            pattern="microservice",
            components=[
                Component(name="AuthService", responsibility="Authentication", tech_stack="python"),
                Component(name="UserService", responsibility="User management", tech_stack="python"),
            ],
        ),
    )


class TestFullAgentPipeline:
    def test_requirement_to_code_to_test_to_review(self):
        prd = _make_prd()
        tdd = _make_tdd()

        req_agent = RequirementAnalysisAgent()
        req_result = req_agent.run(prd, AgentContext(workflow_id="wf-e2e-001"))
        assert req_result.success
        spec = req_result.output
        assert isinstance(spec, RequirementSpec)
        assert len(spec.requirements) == 3
        assert len(spec.ambiguities) > 0
        assert spec.feasibility_assessment is not None
        assert len(spec.task_breakdown) > 0

        codegen_agent = CodeGenerationAgent()
        codegen_result = codegen_agent.run(
            {"tdd": tdd, "requirements": spec.requirements, "language": "python"},
            AgentContext(workflow_id="wf-e2e-001"),
        )
        assert codegen_result.success
        code_output = codegen_result.output
        assert isinstance(code_output, CodeOutput)
        assert len(code_output.files) > 0
        assert len(code_output.test_files) > 0

        testgen_agent = TestGenerationAgent()
        testgen_result = testgen_agent.run(
            {
                "spec": spec.requirements,
                "code_output": {"files": [{"path": f.path, "description": f.description} for f in code_output.files]},
                "language": "python",
            },
            AgentContext(workflow_id="wf-e2e-001"),
        )
        assert testgen_result.success
        test_output = testgen_result.output
        assert isinstance(test_output, TestOutput)
        assert len(test_output.test_files) > 0

        all_code = "\n".join(f.content for f in code_output.files)
        review_agent = CodeReviewAgent()
        review_result = review_agent.run(
            {"diff": all_code, "files": [{"path": f.path, "content": f.content} for f in code_output.files]},
            AgentContext(workflow_id="wf-e2e-001"),
        )
        assert review_result.success
        review_output = review_result.output
        assert isinstance(review_output, ReviewResult)
        assert 0.0 <= review_output.quality_score <= 10.0

    def test_pipeline_metrics_collected(self):
        prd = _make_prd()
        tdd = _make_tdd()

        req_result = RequirementAnalysisAgent().run(prd, AgentContext())
        codegen_result = CodeGenerationAgent().run({"tdd": tdd}, AgentContext())
        testgen_result = TestGenerationAgent().run(
            {"spec": [], "code_output": {"files": [{"path": "x.py", "description": "X"}]}},
            AgentContext(),
        )
        review_result = CodeReviewAgent().run({"diff": "x = 1"}, AgentContext())

        assert "requirement_count" in req_result.metrics
        assert "file_count" in codegen_result.metrics
        assert "test_file_count" in testgen_result.metrics
        assert "quality_score" in review_result.metrics


class TestDistributedAgentPipeline:
    def test_cross_region_handoff_between_agents(self):
        lock_mgr = DistributedLockManager()
        handoff_mgr = HandoffManager()
        scheduler = TimezoneAwareScheduler()
        notifier = NotificationRouter()
        event_bus = EventBus()

        events: list[Event] = []
        event_bus.subscribe("HandoffInitiated", lambda e: events.append(e))

        prd = _make_prd()
        req_agent = RequirementAnalysisAgent()

        lock_result = lock_mgr.acquire_lock(
            resource_type="document",
            resource_id="PRD-e2e-001",
            requester=req_agent.agent_id,
            mode=LockMode.EXCLUSIVE,
        )
        assert lock_result.success

        req_result = req_agent.run(prd, AgentContext(region="ap-east"))
        assert req_result.success

        schedule = scheduler.schedule_handoff("UTC+8", "UTC-5")
        assert schedule.mode in (CollaborationMode.SYNC, CollaborationMode.ASYNC)

        pkg = HandoffPackage(
            task_id="task-e2e-handoff",
            from_agent_or_user=req_agent.agent_id,
            from_region="ap-east",
            from_timezone="UTC+8",
            to_agent_or_user="codegen-agent-eu",
            to_region="eu-west",
            to_timezone="UTC-5",
            artifacts={"prd": "PRD-e2e-001@v1", "spec": "spec-output"},
            context_snapshot={
                "reasoning_chain": "Analyzed 3 requirements, detected ambiguities",
                "decisions_made": ["Use microservice architecture"],
                "open_questions": ["Should we support OAuth?"],
            },
        )
        handoff_mgr.create_handoff(pkg)

        event_bus.publish(event_bus.create_event(
            event_type="HandoffInitiated",
            source=req_agent.agent_id,
            payload={"handoff_id": pkg.id, "task_id": pkg.task_id},
        ))

        assert len(events) == 1

        notifier.send_to_channels(
            recipient="codegen-agent-eu",
            channels=[NotificationChannel.IN_APP, NotificationChannel.SLACK],
            subject="New handoff: task-e2e-handoff",
            body=f"Handoff {pkg.id} from {req_agent.agent_id}",
        )

        accepted = handoff_mgr.accept_handoff(pkg.id, "codegen-agent-eu", "Context received")
        assert accepted is not None
        assert accepted.status == HandoffStatus.ACCEPTED

        lock_mgr.release_lock(lock_result.lock_id, req_agent.agent_id)

    def test_concurrent_agent_execution(self):
        results: list[AgentResult] = []
        errors: list[str] = []

        def run_requirement_agent(idx: int) -> None:
            prd = _make_prd()
            agent = RequirementAnalysisAgent()
            ctx = AgentContext(region=f"region-{idx}", tenant_id=f"tenant-{idx}")
            result = agent.run(prd, ctx)
            if result.success:
                results.append(result)
            else:
                errors.append(f"Agent {idx} failed: {result.errors}")

        threads = [threading.Thread(target=run_requirement_agent, args=(i,)) for i in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(results) == 5
        assert len(errors) == 0
        for r in results:
            assert len(r.output.requirements) == 3

    def test_lock_protected_pipeline(self):
        lock_mgr = DistributedLockManager()
        prd = _make_prd()

        lock1 = lock_mgr.acquire_lock("document", "PRD-e2e-001", "agent-ap", LockMode.EXCLUSIVE)
        assert lock1.success

        lock2 = lock_mgr.acquire_lock("document", "PRD-e2e-001", "agent-eu", LockMode.EXCLUSIVE)
        assert not lock2.success

        req_agent = RequirementAnalysisAgent()
        result = req_agent.run(prd, AgentContext())
        assert result.success

        lock_mgr.release_lock(lock1.lock_id, "agent-ap")

        lock3 = lock_mgr.acquire_lock("document", "PRD-e2e-001", "agent-eu", LockMode.EXCLUSIVE)
        assert lock3.success


class TestCollaborationAgentInPipeline:
    def test_collaboration_agent_coordinates_full_pipeline(self):
        collab = CollaborationAgent()
        prd = _make_prd()
        tdd = _make_tdd()

        coord_result = collab.run(
            {
                "action": "coordinate_task",
                "resource_type": "document",
                "resource_id": "PRD-e2e-001",
                "assignees": ["req-agent", "codegen-agent"],
                "from_tz": "UTC+8",
                "to_tz": "UTC-5",
            },
            AgentContext(workflow_id="wf-collab-001"),
        )
        assert coord_result.success

        lock_result = collab.run(
            {
                "action": "acquire_lock",
                "resource_type": "document",
                "resource_id": "PRD-e2e-001",
                "requester": "req-agent",
            },
            AgentContext(),
        )
        assert lock_result.success

        req_agent = RequirementAnalysisAgent()
        req_result = req_agent.run(prd, AgentContext())
        assert req_result.success

        codegen_agent = CodeGenerationAgent()
        codegen_result = codegen_agent.run({"tdd": tdd}, AgentContext())
        assert codegen_result.success

        handoff_result = collab.run(
            {
                "action": "create_handoff",
                "task_id": "task-pipeline",
                "from": "req-agent",
                "from_region": "ap-east",
                "from_tz": "UTC+8",
                "to": "codegen-agent",
                "to_region": "us-west",
                "to_tz": "UTC-8",
                "artifacts": {"spec": "requirement-spec-v1"},
            },
            AgentContext(),
        )
        assert handoff_result.success

        release_result = collab.run(
            {
                "action": "release_lock",
                "lock_id": lock_result.output["lock_id"],
                "requester": "req-agent",
            },
            AgentContext(),
        )
        assert release_result.success


class TestAgentErrorHandling:
    def test_requirement_agent_invalid_input(self):
        agent = RequirementAnalysisAgent()
        result = agent.run(12345, AgentContext())
        assert not result.success
        assert result.status == AgentStatus.FAILED

    def test_codegen_agent_no_input(self):
        agent = CodeGenerationAgent()
        result = agent.run({}, AgentContext())
        assert not result.success

    def test_testgen_agent_invalid_input(self):
        agent = TestGenerationAgent()
        result = agent.run("invalid", AgentContext())
        assert not result.success

    def test_review_agent_no_input(self):
        agent = CodeReviewAgent()
        result = agent.run({}, AgentContext())
        assert not result.success

    def test_collaboration_agent_invalid_input(self):
        agent = CollaborationAgent()
        result = agent.run("invalid", AgentContext())
        assert not result.success


class TestAgentContextPropagation:
    def test_context_propagated_across_pipeline(self):
        prd = _make_prd()
        tdd = _make_tdd()
        ctx = AgentContext(
            workflow_id="wf-prop-001",
            correlation_id="corr-001",
            region="ap-east",
            tenant_id="tenant-001",
        )

        req_agent = RequirementAnalysisAgent()
        req_result = req_agent.run(prd, ctx)
        assert req_result.task_id == ctx.task_id
        assert req_result.agent_type == "requirement_analysis"

        codegen_agent = CodeGenerationAgent()
        codegen_result = codegen_agent.run({"tdd": tdd}, ctx)
        assert codegen_result.task_id == ctx.task_id
        assert codegen_result.agent_type == "code_generation"

    def test_duration_recorded(self):
        prd = _make_prd()
        agent = RequirementAnalysisAgent()
        result = agent.run(prd, AgentContext())
        assert result.duration_seconds >= 0


class TestAgentResultConsistency:
    def test_all_agents_return_agent_result(self):
        prd = _make_prd()
        tdd = _make_tdd()

        results = [
            RequirementAnalysisAgent().run(prd, AgentContext()),
            CodeGenerationAgent().run({"tdd": tdd}, AgentContext()),
            TestGenerationAgent().run(
                {"spec": [], "code_output": {"files": [{"path": "x.py", "description": "X"}]}},
                AgentContext(),
            ),
            CodeReviewAgent().run({"diff": "x = 1"}, AgentContext()),
            CollaborationAgent().run(
                {"action": "coordinate_task", "resource_type": "document", "resource_id": "doc-1"},
                AgentContext(),
            ),
        ]

        for result in results:
            assert isinstance(result, AgentResult)
            assert result.agent_id != ""
            assert result.agent_type != ""
            assert result.task_id != ""
            assert result.started_at > 0
            assert result.completed_at > 0
            assert result.status in (AgentStatus.COMPLETED, AgentStatus.FAILED)
