from __future__ import annotations

import threading
import time

import pytest

from src.agents.base import AgentContext, AgentResult, AgentStatus, BaseAgent, ToolRegistry
from src.agents.requirement import (
    AMBIGUITY_PATTERNS,
    CLARIFICATION_TEMPLATES,
    Ambiguity,
    FeasibilityAssessment,
    RequirementAnalysisAgent,
    RequirementSpec,
    TaskItem,
)
from src.infra.lock import DistributedLockManager, LockMode
from src.uds.models import (
    AcceptanceCriterion,
    Background,
    Effort,
    PRDDocument,
    PRDMetadata,
    Priority,
    Requirement,
    RequirementType,
)


def _make_prd(
    requirements: list[Requirement] | None = None,
    background: Background | None = None,
    data_models: list | None = None,
    api_contracts: list | None = None,
) -> PRDDocument:
    return PRDDocument(
        metadata=PRDMetadata(id="PRD-test-001", title="Test PRD", author="tester"),
        background=background or Background(
            business_context="Test business context",
            user_scenario="Test user scenario",
            current_pain_points="Test pain points",
        ),
        requirements=requirements or [
            Requirement(
                id="REQ-1",
                title="User login",
                type=RequirementType.FUNCTIONAL,
                description="Users should be able to log in",
                acceptance_criteria=[
                    AcceptanceCriterion(criterion="Login succeeds with valid credentials"),
                ],
            ),
        ],
        data_models=data_models or [],
        api_contracts=api_contracts or [],
    )


class TestRequirementExtraction:
    def test_extract_requirements_from_prd(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd(requirements=[
            Requirement(
                id="REQ-1",
                title="Create user",
                type=RequirementType.FUNCTIONAL,
                description="Admin can create a new user",
            ),
            Requirement(
                id="REQ-2",
                title="Delete user",
                type=RequirementType.FUNCTIONAL,
                description="Admin can delete a user",
            ),
        ])
        ctx = AgentContext()
        result = agent.run(prd, ctx)
        assert result.success
        spec = result.output
        assert isinstance(spec, RequirementSpec)
        assert len(spec.requirements) == 2

    def test_extract_fills_description_from_title(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd(requirements=[
            Requirement(
                id="REQ-1",
                title="Feature A",
                type=RequirementType.FUNCTIONAL,
                description="Feature A",
            ),
        ])
        ctx = AgentContext()
        result = agent.run(prd, ctx)
        assert result.success
        assert result.output.requirements[0].description == "Feature A"

    def test_auto_generates_acceptance_criteria_for_functional(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd(requirements=[
            Requirement(
                id="REQ-1",
                title="Search",
                type=RequirementType.FUNCTIONAL,
                description="Users can search",
                acceptance_criteria=[],
            ),
        ])
        ctx = AgentContext()
        result = agent.run(prd, ctx)
        assert result.success
        req = result.output.requirements[0]
        assert len(req.acceptance_criteria) > 0

    def test_no_auto_criteria_for_non_functional(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd(requirements=[
            Requirement(
                id="REQ-1",
                title="Performance",
                type=RequirementType.NON_FUNCTIONAL,
                description="Response time should be fast",
                acceptance_criteria=[],
            ),
        ])
        ctx = AgentContext()
        result = agent.run(prd, ctx)
        assert result.success
        req = result.output.requirements[0]
        assert len(req.acceptance_criteria) == 0

    def test_metrics_include_requirement_count(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd(requirements=[
            Requirement(id="REQ-1", title="R1", type=RequirementType.FUNCTIONAL, description="D1"),
            Requirement(id="REQ-2", title="R2", type=RequirementType.FUNCTIONAL, description="D2"),
            Requirement(id="REQ-3", title="R3", type=RequirementType.NON_FUNCTIONAL, description="D3"),
        ])
        ctx = AgentContext()
        result = agent.run(prd, ctx)
        assert result.success
        assert result.metrics["requirement_count"] == 3.0


class TestAmbiguityDetection:
    def test_detect_modal_verb_ambiguity(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd(requirements=[
            Requirement(
                id="REQ-1",
                title="Login",
                type=RequirementType.FUNCTIONAL,
                description="Users should be able to log in",
            ),
        ])
        ctx = AgentContext()
        result = agent.run(prd, ctx)
        assert result.success
        modal_ambiguities = [a for a in result.output.ambiguities if a.type == "modal_verb"]
        assert len(modal_ambiguities) > 0

    def test_detect_vague_metric(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd(requirements=[
            Requirement(
                id="REQ-1",
                title="Performance",
                type=RequirementType.NON_FUNCTIONAL,
                description="The system should be fast and efficient",
            ),
        ])
        ctx = AgentContext()
        result = agent.run(prd, ctx)
        assert result.success
        vague = [a for a in result.output.ambiguities if a.type == "vague_metric"]
        assert len(vague) > 0

    def test_detect_vague_security(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd(requirements=[
            Requirement(
                id="REQ-1",
                title="Security",
                type=RequirementType.NON_FUNCTIONAL,
                description="The system must be secure",
            ),
        ])
        ctx = AgentContext()
        result = agent.run(prd, ctx)
        assert result.success
        sec = [a for a in result.output.ambiguities if a.type == "vague_security"]
        assert len(sec) > 0

    def test_detect_missing_business_context(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd(background=Background(business_context="", user_scenario="test"))
        ctx = AgentContext()
        result = agent.run(prd, ctx)
        assert result.success
        missing = [a for a in result.output.ambiguities if a.type == "missing_context"]
        assert len(missing) > 0

    def test_detect_missing_user_scenario(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd(background=Background(business_context="test", user_scenario=""))
        ctx = AgentContext()
        result = agent.run(prd, ctx)
        assert result.success
        missing = [a for a in result.output.ambiguities if a.type == "missing_scenario"]
        assert len(missing) > 0

    def test_no_ambiguity_for_clear_requirement(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd(requirements=[
            Requirement(
                id="REQ-1",
                title="Create user",
                type=RequirementType.FUNCTIONAL,
                description="Admin creates user with username and email",
                acceptance_criteria=[
                    AcceptanceCriterion(criterion="User created with valid data"),
                ],
            ),
        ])
        ctx = AgentContext()
        result = agent.run(prd, ctx)
        assert result.success
        pattern_ambiguities = [
            a for a in result.output.ambiguities
            if a.type not in ("missing_context", "missing_scenario")
        ]
        assert len(pattern_ambiguities) == 0

    def test_metrics_include_ambiguity_count(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd(requirements=[
            Requirement(
                id="REQ-1",
                title="Secure login",
                type=RequirementType.NON_FUNCTIONAL,
                description="System must be secure and fast",
            ),
        ])
        ctx = AgentContext()
        result = agent.run(prd, ctx)
        assert result.success
        assert result.metrics["ambiguity_count"] > 0


class TestClarificationQuestions:
    def test_questions_generated_for_ambiguities(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd(requirements=[
            Requirement(
                id="REQ-1",
                title="Login",
                type=RequirementType.FUNCTIONAL,
                description="Users should be able to log in securely",
            ),
        ])
        ctx = AgentContext()
        result = agent.run(prd, ctx)
        assert result.success
        assert len(result.output.clarification_questions) > 0

    def test_question_references_requirement_id(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd(requirements=[
            Requirement(
                id="REQ-42",
                title="Feature",
                type=RequirementType.FUNCTIONAL,
                description="Should support fast response",
            ),
        ])
        ctx = AgentContext()
        result = agent.run(prd, ctx)
        assert result.success
        for q in result.output.clarification_questions:
            if "REQ-42" in q or "general" in q:
                break
        else:
            pytest.fail("No question references the requirement ID")

    def test_metrics_include_question_count(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd(requirements=[
            Requirement(
                id="REQ-1",
                title="Feature",
                type=RequirementType.FUNCTIONAL,
                description="Should be user-friendly and fast",
            ),
        ])
        ctx = AgentContext()
        result = agent.run(prd, ctx)
        assert result.success
        assert result.metrics["question_count"] > 0


class TestFeasibilityAssessment:
    def test_basic_feasibility_returned(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd()
        ctx = AgentContext()
        result = agent.run(prd, ctx)
        assert result.success
        fa = result.output.feasibility_assessment
        assert isinstance(fa, FeasibilityAssessment)
        assert 0.0 <= fa.overall_score <= 1.0
        assert 0.0 <= fa.technical_feasibility <= 1.0
        assert 0.0 <= fa.resource_availability <= 1.0
        assert 0.0 <= fa.timeline_risk <= 1.0

    def test_high_effort_requirements_lower_timeline(self):
        agent = RequirementAnalysisAgent()
        prd_heavy = _make_prd(requirements=[
            Requirement(id="REQ-1", title="R1", type=RequirementType.FUNCTIONAL, description="D1", estimated_effort=Effort.L),
            Requirement(id="REQ-2", title="R2", type=RequirementType.FUNCTIONAL, description="D2", estimated_effort=Effort.XL),
            Requirement(id="REQ-3", title="R3", type=RequirementType.FUNCTIONAL, description="D3", estimated_effort=Effort.L),
            Requirement(id="REQ-4", title="R4", type=RequirementType.FUNCTIONAL, description="D4", estimated_effort=Effort.L),
        ])
        prd_light = _make_prd(requirements=[
            Requirement(id="REQ-1", title="R1", type=RequirementType.FUNCTIONAL, description="D1", estimated_effort=Effort.S),
            Requirement(id="REQ-2", title="R2", type=RequirementType.FUNCTIONAL, description="D2", estimated_effort=Effort.M),
        ])
        heavy_result = agent.run(prd_heavy, AgentContext())
        light_result = agent.run(prd_light, AgentContext())
        assert heavy_result.output.feasibility_assessment.timeline_risk < light_result.output.feasibility_assessment.timeline_risk

    def test_data_models_boost_technical_score(self):
        agent = RequirementAnalysisAgent()
        from src.uds.models import DataModel, DataModelField
        prd_with_models = _make_prd(data_models=[
            DataModel(name="User", fields=[DataModelField(name="id", type="str")]),
        ])
        prd_no_models = _make_prd(data_models=[])
        with_result = agent.run(prd_with_models, AgentContext())
        without_result = agent.run(prd_no_models, AgentContext())
        assert with_result.output.feasibility_assessment.technical_feasibility >= without_result.output.feasibility_assessment.technical_feasibility

    def test_missing_non_functional_lowers_tech_score(self):
        agent = RequirementAnalysisAgent()
        prd_func_only = _make_prd(requirements=[
            Requirement(id="REQ-1", title="R1", type=RequirementType.FUNCTIONAL, description="D1"),
        ])
        prd_mixed = _make_prd(requirements=[
            Requirement(id="REQ-1", title="R1", type=RequirementType.FUNCTIONAL, description="D1"),
            Requirement(id="REQ-2", title="R2", type=RequirementType.NON_FUNCTIONAL, description="D2"),
        ])
        func_result = agent.run(prd_func_only, AgentContext())
        mixed_result = agent.run(prd_mixed, AgentContext())
        assert func_result.output.feasibility_assessment.technical_feasibility < mixed_result.output.feasibility_assessment.technical_feasibility

    def test_metrics_include_feasibility_score(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd()
        result = agent.run(prd, AgentContext())
        assert result.success
        assert "feasibility_score" in result.metrics


class TestTaskBreakdown:
    def test_large_requirement_split_into_subtasks(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd(requirements=[
            Requirement(
                id="REQ-1",
                title="Complex feature",
                type=RequirementType.FUNCTIONAL,
                description="A complex feature requiring design, implementation, and testing",
                estimated_effort=Effort.L,
            ),
        ])
        ctx = AgentContext()
        result = agent.run(prd, ctx)
        assert result.success
        tasks = result.output.task_breakdown
        assert len(tasks) == 3
        assert any("Design" in t.title for t in tasks)
        assert any("Implement" in t.title for t in tasks)
        assert any("Test" in t.title for t in tasks)

    def test_small_requirement_single_task(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd(requirements=[
            Requirement(
                id="REQ-1",
                title="Simple feature",
                type=RequirementType.FUNCTIONAL,
                description="A simple feature",
                estimated_effort=Effort.S,
            ),
        ])
        ctx = AgentContext()
        result = agent.run(prd, ctx)
        assert result.success
        tasks = result.output.task_breakdown
        assert len(tasks) == 1

    def test_task_dependencies_for_large_requirements(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd(requirements=[
            Requirement(
                id="REQ-1",
                title="Complex feature",
                type=RequirementType.FUNCTIONAL,
                description="Complex",
                estimated_effort=Effort.XL,
            ),
        ])
        ctx = AgentContext()
        result = agent.run(prd, ctx)
        assert result.success
        tasks = result.output.task_breakdown
        impl_task = [t for t in tasks if "Implement" in t.title][0]
        assert len(impl_task.dependencies) > 0

    def test_metrics_include_task_count(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd(requirements=[
            Requirement(id="REQ-1", title="R1", type=RequirementType.FUNCTIONAL, description="D1", estimated_effort=Effort.L),
            Requirement(id="REQ-2", title="R2", type=RequirementType.FUNCTIONAL, description="D2", estimated_effort=Effort.S),
        ])
        result = agent.run(prd, AgentContext())
        assert result.success
        assert result.metrics["task_count"] == 4.0


class TestRequirementAgentWithDistributedLock:
    def test_agent_with_lock_acquire_release(self):
        lock_mgr = DistributedLockManager()
        agent = RequirementAnalysisAgent()
        prd = _make_prd()

        lock_result = lock_mgr.acquire_lock(
            resource_type="document",
            resource_id="PRD-test-001",
            requester=agent.agent_id,
            mode=LockMode.EXCLUSIVE,
        )
        assert lock_result.success

        ctx = AgentContext()
        result = agent.run(prd, ctx)
        assert result.success

        released = lock_mgr.release_lock(lock_result.lock_id, agent.agent_id)
        assert released

    def test_concurrent_agents_with_lock(self):
        lock_mgr = DistributedLockManager()
        results: list[AgentResult] = []
        errors: list[str] = []

        def agent_work(agent_id: str, idx: int) -> None:
            agent = RequirementAnalysisAgent()
            prd = _make_prd()
            lock_result = lock_mgr.acquire_lock(
                resource_type="document",
                resource_id=f"PRD-concurrent-{idx}",
                requester=agent_id,
            )
            if lock_result.success:
                try:
                    result = agent.run(prd, AgentContext())
                    results.append(result)
                finally:
                    lock_mgr.release_lock(lock_result.lock_id, agent_id)
            else:
                errors.append(f"Agent {agent_id} could not acquire lock")

        threads = [
            threading.Thread(target=agent_work, args=(f"agent-{i}", i))
            for i in range(5)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(results) == 5
        assert all(r.success for r in results)

    def test_lock_conflict_between_agents(self):
        lock_mgr = DistributedLockManager()
        lock1 = lock_mgr.acquire_lock("document", "PRD-shared-001", "agent-1", LockMode.EXCLUSIVE)
        assert lock1.success

        lock2 = lock_mgr.acquire_lock("document", "PRD-shared-001", "agent-2", LockMode.EXCLUSIVE)
        assert not lock2.success
        assert lock2.conflict_with == "agent-1"

        lock_mgr.release_lock(lock1.lock_id, "agent-1")

        lock3 = lock_mgr.acquire_lock("document", "PRD-shared-001", "agent-2", LockMode.EXCLUSIVE)
        assert lock3.success

    def test_agent_run_with_context_propagation(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd()
        ctx = AgentContext(
            workflow_id="wf-001",
            correlation_id="corr-001",
            region="ap-east",
            tenant_id="tenant-001",
        )
        result = agent.run(prd, ctx)
        assert result.success
        assert result.agent_type == "requirement_analysis"
        assert result.task_id == ctx.task_id


class TestRequirementAgentInputValidation:
    def test_invalid_input_type(self):
        agent = RequirementAnalysisAgent()
        result = agent.run("not a prd", AgentContext())
        assert not result.success
        assert "Unsupported input type" in result.errors[0]

    def test_invalid_dict_input(self):
        agent = RequirementAnalysisAgent()
        result = agent.run({"invalid": "data"}, AgentContext())
        assert not result.success

    def test_valid_dict_input(self):
        agent = RequirementAnalysisAgent()
        prd = _make_prd()
        prd_dict = prd.model_dump()
        result = agent.run(prd_dict, AgentContext())
        assert result.success


class TestRequirementAgentToolRegistry:
    def test_default_tools_registered(self):
        agent = RequirementAnalysisAgent()
        tools = agent.tools.list_tools()
        assert "read_document" in tools
        assert "search_history" in tools
        assert "emit_event" in tools
        assert "generate_questions" in tools

    def test_tool_execution(self):
        agent = RequirementAnalysisAgent()
        result = agent.tools.execute("generate_questions", context="test context")
        assert isinstance(result, list)
        assert len(result) > 0

    def test_agent_status_transitions(self):
        agent = RequirementAnalysisAgent()
        assert agent.status == AgentStatus.IDLE
        prd = _make_prd()
        result = agent.run(prd, AgentContext())
        assert agent.status in (AgentStatus.COMPLETED, AgentStatus.FAILED)
        assert result.status == AgentStatus.COMPLETED
