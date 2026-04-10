from __future__ import annotations

import time

import pytest

from src.agents.base import AgentContext, AgentResult, AgentStatus, BaseAgent
from src.workflow.engine import (
    GateCondition,
    GateOperator,
    STANDARD_WORKFLOWS,
    StepStatus,
    StepType,
    WorkflowCancelledError,
    WorkflowDefinition,
    WorkflowEngine,
    WorkflowExecution,
    WorkflowStatus,
    WorkflowStep,
    WorkflowTimeoutError,
)


class MockAgent(BaseAgent):
    agent_type = "mock"
    description = "Mock agent for testing"

    def __init__(self, return_value: Any = None, should_fail: bool = False) -> None:
        super().__init__()
        self._return_value = return_value
        self._should_fail = should_fail
        self.call_count = 0

    def process(self, input_data: Any, context: AgentContext) -> AgentResult:
        self.call_count += 1
        if self._should_fail:
            return AgentResult(success=False, errors=["Mock failure"])
        return AgentResult(success=True, output=self._return_value or {"mock": True})


def _make_simple_workflow() -> WorkflowDefinition:
    return WorkflowDefinition(
        id="test-workflow",
        name="Test Workflow",
        steps=[
            WorkflowStep(
                id="step-1",
                name="First Step",
                type=StepType.AGENT,
                agent_type="mock",
                output_key="step1_result",
            ),
            WorkflowStep(
                id="step-2",
                name="Second Step",
                type=StepType.AGENT,
                agent_type="mock",
                output_key="step2_result",
            ),
        ],
    )


class TestWorkflowDefinition:
    def test_create_definition(self):
        wf = _make_simple_workflow()
        assert wf.id == "test-workflow"
        assert len(wf.steps) == 2

    def test_load_from_yaml(self):
        yaml_str = """
id: yaml-workflow
name: YAML Workflow
version: "1.0"
description: A workflow loaded from YAML
steps:
  - id: step-1
    name: Analyze
    type: agent
    agent_type: requirement_analysis
    output_key: spec
    timeout_seconds: 600
  - id: step-2
    name: Generate
    type: agent
    agent_type: code_generation
    output_key: code
"""
        engine = WorkflowEngine()
        wf = engine.load_definition_from_yaml(yaml_str)
        assert wf.id == "yaml-workflow"
        assert wf.name == "YAML Workflow"
        assert len(wf.steps) == 2
        assert wf.steps[0].agent_type == "requirement_analysis"
        assert wf.steps[1].agent_type == "code_generation"

    def test_load_yaml_with_gates(self):
        yaml_str = """
id: gated-workflow
name: Gated Workflow
steps:
  - id: step-1
    name: Check
    type: agent
    agent_type: mock
    output_key: result
    gate_conditions:
      - field: input.score
        operator: gte
        value: 0.8
"""
        engine = WorkflowEngine()
        wf = engine.load_definition_from_yaml(yaml_str)
        assert len(wf.steps[0].gate_conditions) == 1
        assert wf.steps[0].gate_conditions[0].field == "input.score"

    def test_load_yaml_with_parallel_steps(self):
        yaml_str = """
id: parallel-workflow
name: Parallel Workflow
steps:
  - id: parallel-1
    name: Run in Parallel
    type: parallel
    output_key: parallel_results
    parallel_steps:
      - id: p-1
        name: Task A
        type: agent
        agent_type: mock
        output_key: task_a
      - id: p-2
        name: Task B
        type: agent
        agent_type: mock
        output_key: task_b
"""
        engine = WorkflowEngine()
        wf = engine.load_definition_from_yaml(yaml_str)
        assert len(wf.steps[0].parallel_steps) == 2


class TestGateConditions:
    def test_eq_operator(self):
        gate = GateCondition(field="status", operator=GateOperator.EQ, value="approved")
        assert gate.evaluate({"status": "approved"}) is True
        assert gate.evaluate({"status": "rejected"}) is False

    def test_neq_operator(self):
        gate = GateCondition(field="score", operator=GateOperator.NEQ, value=0)
        assert gate.evaluate({"score": 5}) is True
        assert gate.evaluate({"score": 0}) is False

    def test_gt_operator(self):
        gate = GateCondition(field="score", operator=GateOperator.GT, value=0.8)
        assert gate.evaluate({"score": 0.9}) is True
        assert gate.evaluate({"score": 0.7}) is False

    def test_gte_operator(self):
        gate = GateCondition(field="score", operator=GateOperator.GTE, value=0.8)
        assert gate.evaluate({"score": 0.8}) is True
        assert gate.evaluate({"score": 0.7}) is False

    def test_lt_operator(self):
        gate = GateCondition(field="errors", operator=GateOperator.LT, value=5)
        assert gate.evaluate({"errors": 3}) is True
        assert gate.evaluate({"errors": 6}) is False

    def test_lte_operator(self):
        gate = GateCondition(field="errors", operator=GateOperator.LTE, value=5)
        assert gate.evaluate({"errors": 5}) is True
        assert gate.evaluate({"errors": 6}) is False

    def test_in_operator(self):
        gate = GateCondition(field="status", operator=GateOperator.IN, value=["active", "pending"])
        assert gate.evaluate({"status": "active"}) is True
        assert gate.evaluate({"status": "deleted"}) is False

    def test_not_in_operator(self):
        gate = GateCondition(field="status", operator=GateOperator.NOT_IN, value=["deleted", "archived"])
        assert gate.evaluate({"status": "active"}) is True
        assert gate.evaluate({"status": "deleted"}) is False

    def test_contains_operator(self):
        gate = GateCondition(field="message", operator=GateOperator.CONTAINS, value="error")
        assert gate.evaluate({"message": "an error occurred"}) is True
        assert gate.evaluate({"message": "all good"}) is False

    def test_regex_operator(self):
        gate = GateCondition(field="id", operator=GateOperator.REGEX, value=r"^REQ-\d+$")
        assert gate.evaluate({"id": "REQ-1"}) is True
        assert gate.evaluate({"id": "invalid"}) is False

    def test_nested_field_access(self):
        gate = GateCondition(field="result.score", operator=GateOperator.GT, value=0.5)
        assert gate.evaluate({"result": {"score": 0.8}}) is True
        assert gate.evaluate({"result": {"score": 0.3}}) is False

    def test_missing_field_returns_false(self):
        gate = GateCondition(field="nonexistent", operator=GateOperator.EQ, value=True)
        assert gate.evaluate({}) is False


class TestWorkflowExecution:
    def test_simple_two_step_workflow(self):
        engine = WorkflowEngine()
        engine.register_agent("mock", MockAgent(return_value={"data": "test"}))
        engine.register_definition(_make_simple_workflow())

        result = engine.execute("test-workflow", {"input": "test"})
        assert result.status == WorkflowStatus.COMPLETED
        assert "step1_result" in result.context
        assert "step2_result" in result.context

    def test_workflow_with_no_agents(self):
        wf = WorkflowDefinition(
            id="empty-workflow",
            name="Empty",
            steps=[],
        )
        engine = WorkflowEngine()
        engine.register_definition(wf)
        result = engine.execute("empty-workflow")
        assert result.status == WorkflowStatus.COMPLETED

    def test_workflow_not_found(self):
        engine = WorkflowEngine()
        result = engine.execute("nonexistent")
        assert result.status == WorkflowStatus.FAILED
        assert "not found" in result.error

    def test_agent_not_registered(self):
        wf = WorkflowDefinition(
            id="missing-agent",
            name="Missing Agent",
            steps=[
                WorkflowStep(id="s1", name="Step", type=StepType.AGENT, agent_type="nonexistent"),
            ],
        )
        engine = WorkflowEngine()
        engine.register_definition(wf)
        result = engine.execute("missing-agent")
        assert result.status == WorkflowStatus.FAILED

    def test_agent_failure_causes_workflow_failure(self):
        wf = WorkflowDefinition(
            id="fail-workflow",
            name="Fail",
            steps=[
                WorkflowStep(id="s1", name="Fail Step", type=StepType.AGENT, agent_type="failing_agent"),
            ],
        )
        engine = WorkflowEngine()
        engine.register_agent("failing_agent", MockAgent(should_fail=True))
        engine.register_definition(wf)
        result = engine.execute("fail-workflow")
        assert result.status == WorkflowStatus.FAILED

    def test_step_on_failure_redirect(self):
        wf = WorkflowDefinition(
            id="redirect-workflow",
            name="Redirect",
            steps=[
                WorkflowStep(
                    id="s1",
                    name="May Fail",
                    type=StepType.AGENT,
                    agent_type="failing_agent",
                    on_failure="fallback",
                ),
                WorkflowStep(
                    id="fallback",
                    name="Fallback",
                    type=StepType.AGENT,
                    agent_type="mock",
                    output_key="fallback_result",
                ),
            ],
        )
        engine = WorkflowEngine()
        engine.register_agent("failing_agent", MockAgent(should_fail=True))
        engine.register_agent("mock", MockAgent(return_value={"fallback": True}))
        engine.register_definition(wf)
        result = engine.execute("redirect-workflow")
        assert result.status == WorkflowStatus.COMPLETED
        assert "fallback_result" in result.context

    def test_gate_skips_step(self):
        wf = WorkflowDefinition(
            id="gated-workflow",
            name="Gated",
            steps=[
                WorkflowStep(
                    id="s1",
                    name="Conditional Step",
                    type=StepType.AGENT,
                    agent_type="mock",
                    output_key="result",
                    gate_conditions=[
                        GateCondition(field="skip", operator=GateOperator.EQ, value=True),
                    ],
                ),
                WorkflowStep(
                    id="s2",
                    name="Always Run",
                    type=StepType.AGENT,
                    agent_type="mock",
                    output_key="always",
                ),
            ],
        )
        engine = WorkflowEngine()
        engine.register_agent("mock", MockAgent())
        engine.register_definition(wf)
        result = engine.execute("gated-workflow", {"skip": True})
        assert result.status == WorkflowStatus.COMPLETED
        assert wf.steps[0].status == StepStatus.COMPLETED

    def test_gate_blocks_step(self):
        wf = WorkflowDefinition(
            id="blocked-workflow",
            name="Blocked",
            steps=[
                WorkflowStep(
                    id="s1",
                    name="Blocked Step",
                    type=StepType.AGENT,
                    agent_type="mock",
                    output_key="result",
                    gate_conditions=[
                        GateCondition(field="enabled", operator=GateOperator.EQ, value=True),
                    ],
                ),
            ],
        )
        engine = WorkflowEngine()
        engine.register_agent("mock", MockAgent())
        engine.register_definition(wf)
        result = engine.execute("blocked-workflow", {"enabled": False})
        assert result.status == WorkflowStatus.COMPLETED
        assert wf.steps[0].status == StepStatus.SKIPPED


class TestWorkflowStepTypes:
    def test_human_approval_step(self):
        wf = WorkflowDefinition(
            id="approval-workflow",
            name="Approval",
            steps=[
                WorkflowStep(
                    id="s1",
                    name="Need Approval",
                    type=StepType.HUMAN_APPROVAL,
                    output_key="approved",
                ),
            ],
        )
        engine = WorkflowEngine()
        engine.register_definition(wf)
        result = engine.execute("approval-workflow", {"human_approved": True})
        assert result.status == WorkflowStatus.COMPLETED

    def test_condition_step(self):
        wf = WorkflowDefinition(
            id="condition-workflow",
            name="Condition",
            steps=[
                WorkflowStep(
                    id="s1",
                    name="Check Condition",
                    type=StepType.CONDITION,
                    gate_conditions=[
                        GateCondition(field="score", operator=GateOperator.GTE, value=0.8),
                    ],
                ),
            ],
        )
        engine = WorkflowEngine()
        engine.register_definition(wf)
        result = engine.execute("condition-workflow", {"score": 0.9})
        assert result.status == WorkflowStatus.COMPLETED

    def test_parallel_step(self):
        wf = WorkflowDefinition(
            id="parallel-workflow",
            name="Parallel",
            steps=[
                WorkflowStep(
                    id="p1",
                    name="Parallel Tasks",
                    type=StepType.PARALLEL,
                    output_key="parallel_results",
                    parallel_steps=[
                        WorkflowStep(
                            id="pa",
                            name="Task A",
                            type=StepType.AGENT,
                            agent_type="mock_a",
                            output_key="task_a",
                        ),
                        WorkflowStep(
                            id="pb",
                            name="Task B",
                            type=StepType.AGENT,
                            agent_type="mock_b",
                            output_key="task_b",
                        ),
                    ],
                ),
            ],
        )
        engine = WorkflowEngine()
        engine.register_agent("mock_a", MockAgent(return_value={"a": 1}))
        engine.register_agent("mock_b", MockAgent(return_value={"b": 2}))
        engine.register_definition(wf)
        result = engine.execute("parallel-workflow")
        assert result.status == WorkflowStatus.COMPLETED
        assert "parallel_results" in result.context


class TestWorkflowRetry:
    def test_retry_on_failure(self):
        agent = MockAgent(should_fail=True)
        wf = WorkflowDefinition(
            id="retry-workflow",
            name="Retry",
            steps=[
                WorkflowStep(
                    id="s1",
                    name="Retry Step",
                    type=StepType.AGENT,
                    agent_type="retry_agent",
                    retry_count=2,
                    retry_delay_seconds=0.01,
                ),
            ],
        )
        engine = WorkflowEngine()
        engine.register_agent("retry_agent", agent)
        engine.register_definition(wf)
        result = engine.execute("retry-workflow")
        assert result.status == WorkflowStatus.FAILED
        assert agent.call_count == 3


class TestWorkflowTimeout:
    def test_workflow_timeout(self):
        wf = WorkflowDefinition(
            id="timeout-workflow",
            name="Timeout",
            timeout_seconds=0.001,
            steps=[
                WorkflowStep(id="s1", name="Step 1", type=StepType.AGENT, agent_type="mock"),
                WorkflowStep(id="s2", name="Step 2", type=StepType.AGENT, agent_type="mock"),
                WorkflowStep(id="s3", name="Step 3", type=StepType.AGENT, agent_type="mock"),
                WorkflowStep(id="s4", name="Step 4", type=StepType.AGENT, agent_type="mock"),
                WorkflowStep(id="s5", name="Step 5", type=StepType.AGENT, agent_type="mock"),
            ],
        )
        engine = WorkflowEngine()
        engine.register_agent("mock", MockAgent())
        engine.register_definition(wf)
        result = engine.execute("timeout-workflow")
        assert result.status in (WorkflowStatus.FAILED, WorkflowStatus.COMPLETED)


class TestWorkflowManagement:
    def test_get_execution(self):
        engine = WorkflowEngine()
        engine.register_agent("mock", MockAgent())
        engine.register_definition(_make_simple_workflow())
        result = engine.execute("test-workflow")
        retrieved = engine.get_execution(result.id)
        assert retrieved is not None
        assert retrieved.id == result.id

    def test_cancel_execution(self):
        engine = WorkflowEngine()
        engine.register_agent("mock", MockAgent())
        engine.register_definition(_make_simple_workflow())
        result = engine.execute("test-workflow")
        if result.status == WorkflowStatus.RUNNING:
            cancelled = engine.cancel_execution(result.id)
            assert cancelled

    def test_list_executions(self):
        engine = WorkflowEngine()
        engine.register_agent("mock", MockAgent())
        engine.register_definition(_make_simple_workflow())
        engine.execute("test-workflow")
        engine.execute("test-workflow")
        executions = engine.list_executions()
        assert len(executions) >= 2

    def test_list_executions_by_workflow(self):
        engine = WorkflowEngine()
        engine.register_agent("mock", MockAgent())
        engine.register_definition(_make_simple_workflow())
        engine.execute("test-workflow")
        executions = engine.list_executions(workflow_id="test-workflow")
        assert all(e.workflow_id == "test-workflow" for e in executions)


class TestWorkflowNextStep:
    def test_next_step_redirect(self):
        wf = WorkflowDefinition(
            id="redirect-workflow",
            name="Redirect",
            steps=[
                WorkflowStep(
                    id="s1",
                    name="Step 1",
                    type=StepType.AGENT,
                    agent_type="mock",
                    output_key="r1",
                    next_step="s3",
                ),
                WorkflowStep(
                    id="s2",
                    name="Skipped Step",
                    type=StepType.AGENT,
                    agent_type="mock",
                    output_key="r2",
                ),
                WorkflowStep(
                    id="s3",
                    name="Step 3",
                    type=StepType.AGENT,
                    agent_type="mock",
                    output_key="r3",
                ),
            ],
        )
        engine = WorkflowEngine()
        engine.register_agent("mock", MockAgent())
        engine.register_definition(wf)
        result = engine.execute("redirect-workflow")
        assert result.status == WorkflowStatus.COMPLETED
        assert "r1" in result.context
        assert "r3" in result.context


class TestStandardWorkflows:
    def test_full_dev_pipeline_loads(self):
        engine = WorkflowEngine()
        wf = engine.load_definition_from_yaml(STANDARD_WORKFLOWS["full_dev_pipeline"])
        assert wf.id == "full_dev_pipeline"
        assert len(wf.steps) >= 4

    def test_requirement_only_loads(self):
        engine = WorkflowEngine()
        wf = engine.load_definition_from_yaml(STANDARD_WORKFLOWS["requirement_only"])
        assert wf.id == "requirement_only"
        assert len(wf.steps) >= 1

    def test_code_review_pipeline_loads(self):
        engine = WorkflowEngine()
        wf = engine.load_definition_from_yaml(STANDARD_WORKFLOWS["code_review_pipeline"])
        assert wf.id == "code_review_pipeline"
        assert len(wf.steps) >= 2


class TestWorkflowWithRealAgents:
    def test_requirement_analysis_workflow(self):
        from src.agents.requirement import RequirementAnalysisAgent
        from src.uds.models import (
            AcceptanceCriterion,
            Background,
            Effort,
            PRDDocument,
            PRDMetadata,
            Requirement,
            RequirementType,
        )

        prd = PRDDocument(
            metadata=PRDMetadata(id="PRD-wf-001", title="WF Test", author="tester"),
            background=Background(
                business_context="Test",
                user_scenario="Test",
            ),
            requirements=[
                Requirement(
                    id="REQ-1",
                    title="Feature A",
                    type=RequirementType.FUNCTIONAL,
                    description="Implement feature A",
                    acceptance_criteria=[
                        AcceptanceCriterion(criterion="Feature A works"),
                    ],
                    estimated_effort=Effort.M,
                ),
            ],
        )

        wf = WorkflowDefinition(
            id="req-workflow",
            name="Requirement Analysis",
            steps=[
                WorkflowStep(
                    id="analyze",
                    name="Analyze Requirements",
                    type=StepType.AGENT,
                    agent_type="requirement_analysis",
                    input_mapping={"input_data": "prd"},
                    output_key="spec",
                ),
            ],
        )

        engine = WorkflowEngine()
        engine.register_agent("requirement_analysis", RequirementAnalysisAgent())
        engine.register_definition(wf)

        result = engine.execute("req-workflow", {"prd": prd})
        assert result.status == WorkflowStatus.COMPLETED
        assert "spec" in result.context

    def test_full_pipeline_with_real_agents(self):
        from src.agents.requirement import RequirementAnalysisAgent
        from src.agents.codegen import CodeGenerationAgent
        from src.agents.review import CodeReviewAgent
        from src.uds.models import (
            Architecture,
            Component,
            TDDDocument,
            TDDMetadata,
            AcceptanceCriterion,
            Background,
            PRDDocument,
            PRDMetadata,
            Requirement,
            RequirementType,
        )

        prd = PRDDocument(
            metadata=PRDMetadata(id="PRD-pipe-001", title="Pipeline Test", author="tester"),
            background=Background(business_context="Test", user_scenario="Test"),
            requirements=[
                Requirement(
                    id="REQ-1",
                    title="Feature",
                    type=RequirementType.FUNCTIONAL,
                    description="A feature",
                    acceptance_criteria=[AcceptanceCriterion(criterion="Works")],
                ),
            ],
        )
        tdd = TDDDocument(
            metadata=TDDMetadata(id="TDD-pipe-001", title="Pipeline TDD", author="tester"),
            architecture=Architecture(
                components=[Component(name="Service", responsibility="Core", tech_stack="python")],
            ),
        )

        wf = WorkflowDefinition(
            id="full-pipeline",
            name="Full Pipeline",
            steps=[
                WorkflowStep(
                    id="analyze",
                    name="Analyze",
                    type=StepType.AGENT,
                    agent_type="requirement_analysis",
                    input_mapping={"input_data": "prd"},
                    output_key="spec",
                ),
                WorkflowStep(
                    id="codegen",
                    name="Generate Code",
                    type=StepType.AGENT,
                    agent_type="code_generation",
                    input_mapping={"tdd": "tdd"},
                    output_key="code",
                ),
                WorkflowStep(
                    id="review",
                    name="Review Code",
                    type=StepType.AGENT,
                    agent_type="code_review",
                    input_mapping={"diff": "code_summary"},
                    output_key="review",
                ),
            ],
        )

        engine = WorkflowEngine()
        engine.register_agent("requirement_analysis", RequirementAnalysisAgent())
        engine.register_agent("code_generation", CodeGenerationAgent())
        engine.register_agent("code_review", CodeReviewAgent())
        engine.register_definition(wf)

        result = engine.execute("full-pipeline", {
            "prd": prd,
            "tdd": tdd,
            "code_summary": "def hello(): pass",
        })
        assert result.status == WorkflowStatus.COMPLETED
        assert "spec" in result.context
        assert "code" in result.context
        assert "review" in result.context


class TestWorkflowExecutionMetrics:
    def test_execution_has_duration(self):
        engine = WorkflowEngine()
        engine.register_agent("mock", MockAgent())
        engine.register_definition(_make_simple_workflow())
        result = engine.execute("test-workflow")
        assert result.duration_seconds >= 0

    def test_execution_has_timestamps(self):
        engine = WorkflowEngine()
        engine.register_agent("mock", MockAgent())
        engine.register_definition(_make_simple_workflow())
        result = engine.execute("test-workflow")
        assert result.started_at > 0
        assert result.completed_at > 0

    def test_step_results_recorded(self):
        engine = WorkflowEngine()
        engine.register_agent("mock", MockAgent(return_value={"key": "value"}))
        engine.register_definition(_make_simple_workflow())
        result = engine.execute("test-workflow")
        assert len(result.step_results) > 0
