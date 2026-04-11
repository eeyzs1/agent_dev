from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import yaml

from src.metrics.collector import MetricEventType, MetricsCollector, get_default_collector


class StepType(StrEnum):
    AGENT = "agent"
    HUMAN_APPROVAL = "human_approval"
    CONDITION = "condition"
    PARALLEL = "parallel"
    SUB_WORKFLOW = "sub_workflow"


class StepStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    WAITING_HUMAN = "waiting_human"
    TIMED_OUT = "timed_out"


class WorkflowStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    PAUSED = "paused"
    CANCELLED = "cancelled"


class GateOperator(StrEnum):
    EQ = "eq"
    NEQ = "neq"
    GT = "gt"
    GTE = "gte"
    LT = "lt"
    LTE = "lte"
    IN = "in"
    NOT_IN = "not_in"
    CONTAINS = "contains"
    REGEX = "regex"


@dataclass
class GateCondition:
    field: str = ""
    operator: GateOperator = GateOperator.EQ
    value: Any = None

    def evaluate(self, context: dict[str, Any]) -> bool:
        actual = context
        for key in self.field.split("."):
            if isinstance(actual, dict):
                actual = actual.get(key)
            else:
                return False
            if actual is None:
                return False

        if self.operator == GateOperator.EQ:
            return actual == self.value
        elif self.operator == GateOperator.NEQ:
            return actual != self.value
        elif self.operator == GateOperator.GT:
            return float(actual) > float(self.value)
        elif self.operator == GateOperator.GTE:
            return float(actual) >= float(self.value)
        elif self.operator == GateOperator.LT:
            return float(actual) < float(self.value)
        elif self.operator == GateOperator.LTE:
            return float(actual) <= float(self.value)
        elif self.operator == GateOperator.IN:
            return actual in self.value
        elif self.operator == GateOperator.NOT_IN:
            return actual not in self.value
        elif self.operator == GateOperator.CONTAINS:
            return str(self.value) in str(actual)
        elif self.operator == GateOperator.REGEX:
            return bool(re.search(str(self.value), str(actual)))
        return False


@dataclass
class WorkflowStep:
    id: str = ""
    name: str = ""
    type: StepType = StepType.AGENT
    agent_type: str = ""
    input_mapping: dict[str, str] = field(default_factory=dict)
    output_key: str = ""
    timeout_seconds: float = 300.0
    retry_count: int = 0
    retry_delay_seconds: float = 5.0
    next_step: str = ""
    on_failure: str = ""
    gate_conditions: list[GateCondition] = field(default_factory=list)
    parallel_steps: list[WorkflowStep] = field(default_factory=list)
    status: StepStatus = StepStatus.PENDING
    started_at: float = 0.0
    completed_at: float = 0.0
    result: Any = None
    error: str = ""

    def check_gate(self, context: dict[str, Any]) -> bool:
        if not self.gate_conditions:
            return True
        return all(c.evaluate(context) for c in self.gate_conditions)


@dataclass
class WorkflowDefinition:
    id: str = ""
    name: str = ""
    version: str = "1.0"
    description: str = ""
    steps: list[WorkflowStep] = field(default_factory=list)
    timeout_seconds: float = 3600.0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class WorkflowExecution:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    workflow_id: str = ""
    status: WorkflowStatus = WorkflowStatus.PENDING
    current_step_index: int = 0
    context: dict[str, Any] = field(default_factory=dict)
    step_results: dict[str, Any] = field(default_factory=dict)
    started_at: float = 0.0
    completed_at: float = 0.0
    error: str = ""

    @property
    def duration_seconds(self) -> float:
        if self.started_at and self.completed_at:
            return self.completed_at - self.started_at
        return 0.0


class WorkflowEngine:
    def __init__(
        self,
        agent_registry: dict[str, Any] | None = None,
        metrics_collector: MetricsCollector | None = None,
    ) -> None:
        self.agent_registry: dict[str, Any] = agent_registry or {}
        self._definitions: dict[str, WorkflowDefinition] = {}
        self._executions: dict[str, WorkflowExecution] = {}
        self._event_handlers: list[Any] = []
        self._metrics: MetricsCollector = metrics_collector or get_default_collector()

    def register_agent(self, agent_type: str, agent: Any) -> None:
        self.agent_registry[agent_type] = agent

    def register_definition(self, definition: WorkflowDefinition) -> None:
        self._definitions[definition.id] = definition

    def get_definition(self, workflow_id: str) -> WorkflowDefinition | None:
        return self._definitions.get(workflow_id)

    def load_definition_from_yaml(self, yaml_str: str) -> WorkflowDefinition:
        data = yaml.safe_load(yaml_str)
        return self._parse_definition(data)

    def _parse_definition(self, data: dict[str, Any]) -> WorkflowDefinition:
        steps = []
        for step_data in data.get("steps", []):
            step = self._parse_step(step_data)
            steps.append(step)
        return WorkflowDefinition(
            id=data.get("id", ""),
            name=data.get("name", ""),
            version=data.get("version", "1.0"),
            description=data.get("description", ""),
            steps=steps,
            timeout_seconds=data.get("timeout_seconds", 3600.0),
            metadata=data.get("metadata", {}),
        )

    def _parse_step(self, data: dict[str, Any]) -> WorkflowStep:
        gates = []
        for gate_data in data.get("gate_conditions", []):
            gates.append(GateCondition(
                field=gate_data.get("field", ""),
                operator=GateOperator(gate_data.get("operator", "eq")),
                value=gate_data.get("value"),
            ))
        parallel = []
        for p_data in data.get("parallel_steps", []):
            parallel.append(self._parse_step(p_data))
        return WorkflowStep(
            id=data.get("id", ""),
            name=data.get("name", ""),
            type=StepType(data.get("type", "agent")),
            agent_type=data.get("agent_type", ""),
            input_mapping=data.get("input_mapping", {}),
            output_key=data.get("output_key", ""),
            timeout_seconds=data.get("timeout_seconds", 300.0),
            retry_count=data.get("retry_count", 0),
            retry_delay_seconds=data.get("retry_delay_seconds", 5.0),
            next_step=data.get("next_step", ""),
            on_failure=data.get("on_failure", ""),
            gate_conditions=gates,
            parallel_steps=parallel,
        )

    def execute(
        self,
        workflow_id: str,
        initial_context: dict[str, Any] | None = None,
        execution_id: str = "",
    ) -> WorkflowExecution:
        definition = self._definitions.get(workflow_id)
        if not definition:
            execution = WorkflowExecution(
                id=execution_id or str(uuid.uuid4()),
                workflow_id=workflow_id,
                status=WorkflowStatus.FAILED,
                error=f"Workflow definition '{workflow_id}' not found",
            )
            self._executions[execution.id] = execution
            return execution

        execution = WorkflowExecution(
            id=execution_id or str(uuid.uuid4()),
            workflow_id=workflow_id,
            context=initial_context or {},
            status=WorkflowStatus.RUNNING,
            started_at=time.time(),
        )
        self._executions[execution.id] = execution

        self._metrics.record_event(
            MetricEventType.WORKFLOW_STARTED,
            source="workflow_engine",
            workflow_id=workflow_id,
            task_id=execution.id,
            data={"execution_id": execution.id},
        )

        try:
            self._run_steps(definition.steps, execution, definition.timeout_seconds)
            if execution.status == WorkflowStatus.RUNNING:
                execution.status = WorkflowStatus.COMPLETED
        except WorkflowTimeoutError:
            execution.status = WorkflowStatus.FAILED
            execution.error = "Workflow timed out"
        except WorkflowCancelledError:
            execution.status = WorkflowStatus.CANCELLED
        finally:
            execution.completed_at = time.time()
            self._metrics.record_event(
                MetricEventType.WORKFLOW_COMPLETED,
                source="workflow_engine",
                workflow_id=workflow_id,
                task_id=execution.id,
                data={
                    "execution_id": execution.id,
                    "status": execution.status.value,
                    "duration_seconds": execution.duration_seconds,
                },
            )

        return execution

    def _run_steps(
        self,
        steps: list[WorkflowStep],
        execution: WorkflowExecution,
        timeout_seconds: float,
    ) -> None:
        start = time.time()
        i = 0
        while i < len(steps):
            if time.time() - start > timeout_seconds:
                raise WorkflowTimeoutError()

            step = steps[i]
            step.status = StepStatus.RUNNING
            step.started_at = time.time()

            if not step.check_gate(execution.context):
                step.status = StepStatus.SKIPPED
                step.completed_at = time.time()
                i += 1
                continue

            try:
                if step.type == StepType.AGENT:
                    result = self._execute_agent_step(step, execution)
                    step.result = result
                    step.status = StepStatus.COMPLETED
                elif step.type == StepType.HUMAN_APPROVAL:
                    step.status = StepStatus.WAITING_HUMAN
                    step.result = execution.context.get("human_approved", True)
                    step.status = StepStatus.COMPLETED
                elif step.type == StepType.CONDITION:
                    self._execute_condition_step(step, execution)
                    step.status = StepStatus.COMPLETED
                elif step.type == StepType.PARALLEL:
                    self._execute_parallel_step(step, execution)
                    step.status = StepStatus.COMPLETED
                else:
                    step.status = StepStatus.SKIPPED

            except Exception as e:
                step.error = str(e)
                if step.retry_count > 0:
                    step.retry_count -= 1
                    time.sleep(min(step.retry_delay_seconds, 0.01))
                    continue

                if step.on_failure:
                    next_idx = self._find_step_index(steps, step.on_failure)
                    if next_idx >= 0:
                        i = next_idx
                        continue

                step.status = StepStatus.FAILED
                execution.status = WorkflowStatus.FAILED
                execution.error = f"Step '{step.name}' failed: {e}"
                step.completed_at = time.time()
                self._metrics.record_event(
                    MetricEventType.WORKFLOW_STEP_COMPLETED,
                    source="workflow_engine",
                    workflow_id=execution.workflow_id,
                    task_id=execution.id,
                    data={
                        "step_id": step.id,
                        "step_name": step.name,
                        "step_type": step.type.value,
                        "step_status": step.status.value,
                        "automated": step.type == StepType.AGENT,
                        "error": str(e),
                    },
                )
                return

            step.completed_at = time.time()
            self._metrics.record_event(
                MetricEventType.WORKFLOW_STEP_COMPLETED,
                source="workflow_engine",
                workflow_id=execution.workflow_id,
                task_id=execution.id,
                data={
                    "step_id": step.id,
                    "step_name": step.name,
                    "step_type": step.type.value,
                    "step_status": step.status.value,
                    "automated": step.type == StepType.AGENT,
                },
            )
            if step.output_key and step.result is not None:
                execution.step_results[step.id] = step.result
                if isinstance(step.result, dict) or hasattr(step.result, "__dict__"):
                    execution.context[step.output_key] = step.result
                else:
                    execution.context[step.output_key] = step.result

            if step.next_step:
                next_idx = self._find_step_index(steps, step.next_step)
                if next_idx >= 0:
                    i = next_idx
                    continue

            i += 1

    def _execute_agent_step(self, step: WorkflowStep, execution: WorkflowExecution) -> Any:
        agent = self.agent_registry.get(step.agent_type)
        if not agent:
            raise ValueError(f"Agent '{step.agent_type}' not registered")

        from src.agents.base import AgentContext, AgentResult
        agent_input = self._map_input(step.input_mapping, execution.context)
        if not step.input_mapping:
            agent_input = execution.context
        elif len(step.input_mapping) == 1:
            single_value = list(agent_input.values())[0]
            from src.agents.requirement import RequirementAnalysisAgent
            if isinstance(agent, RequirementAnalysisAgent):
                agent_input = single_value
        ctx = AgentContext(
            workflow_id=execution.workflow_id,
            metadata={"execution_id": execution.id},
        )
        result = agent.run(agent_input, ctx)
        if isinstance(result, AgentResult):
            if not result.success:
                raise RuntimeError(f"Agent failed: {result.errors}")
            return result.output
        return result

    def _map_input(self, mapping: dict[str, str], context: dict[str, Any]) -> dict[str, Any]:
        if not mapping:
            return context
        result = {}
        for target_key, source_path in mapping.items():
            value = context
            for key in source_path.split("."):
                if isinstance(value, dict):
                    value = value.get(key)
                else:
                    value = None
                    break
            result[target_key] = value
        return result

    def _execute_condition_step(self, step: WorkflowStep, execution: WorkflowExecution) -> None:
        if step.gate_conditions:
            all_pass = all(c.evaluate(execution.context) for c in step.gate_conditions)
            execution.context[f"_condition_{step.id}"] = all_pass

    def _execute_parallel_step(self, step: WorkflowStep, execution: WorkflowExecution) -> None:
        import concurrent.futures

        results = {}
        max_workers = len(step.parallel_steps) or 1
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {}
            for p_step in step.parallel_steps:
                future = executor.submit(self._run_single_step, p_step, execution)
                futures[future] = p_step.id

            for future in concurrent.futures.as_completed(futures):
                step_id = futures[future]
                try:
                    results[step_id] = future.result()
                except Exception as e:
                    results[step_id] = {"error": str(e)}

        step.result = results
        if step.output_key:
            execution.context[step.output_key] = results

    def _run_single_step(self, step: WorkflowStep, execution: WorkflowExecution) -> Any:
        step.status = StepStatus.RUNNING
        step.started_at = time.time()
        try:
            if step.type == StepType.AGENT:
                result = self._execute_agent_step(step, execution)
                step.status = StepStatus.COMPLETED
                step.result = result
                return result
        except Exception as e:
            step.status = StepStatus.FAILED
            step.error = str(e)
            raise
        finally:
            step.completed_at = time.time()

    def _find_step_index(self, steps: list[WorkflowStep], step_id: str) -> int:
        for i, s in enumerate(steps):
            if s.id == step_id:
                return i
        return -1

    def get_execution(self, execution_id: str) -> WorkflowExecution | None:
        return self._executions.get(execution_id)

    def cancel_execution(self, execution_id: str) -> bool:
        execution = self._executions.get(execution_id)
        if execution and execution.status == WorkflowStatus.RUNNING:
            execution.status = WorkflowStatus.CANCELLED
            return True
        return False

    def list_executions(self, workflow_id: str = "") -> list[WorkflowExecution]:
        executions = list(self._executions.values())
        if workflow_id:
            executions = [e for e in executions if e.workflow_id == workflow_id]
        return executions


class WorkflowTimeoutError(Exception):
    pass


class WorkflowCancelledError(Exception):
    pass


STANDARD_WORKFLOWS: dict[str, str] = {
    "full_dev_pipeline": """
id: full_dev_pipeline
name: Full Development Pipeline
version: "1.0"
description: Complete pipeline from requirement analysis to code review
timeout_seconds: 7200
steps:
  - id: analyze_requirements
    name: Analyze Requirements
    type: agent
    agent_type: requirement_analysis
    output_key: requirement_spec
    timeout_seconds: 600
    next_step: generate_code

  - id: generate_code
    name: Generate Code
    type: agent
    agent_type: code_generation
    input_mapping:
      tdd: tdd
      requirements: requirement_spec.requirements
    output_key: code_output
    timeout_seconds: 900
    next_step: generate_tests

  - id: generate_tests
    name: Generate Tests
    type: agent
    agent_type: test_generation
    input_mapping:
      spec: requirement_spec.requirements
      code_output: code_output
    output_key: test_output
    timeout_seconds: 600
    next_step: review_code

  - id: review_code
    name: Review Code
    type: agent
    agent_type: code_review
    input_mapping:
      diff: code_output
    output_key: review_result
    timeout_seconds: 300
    gate_conditions:
      - field: review_result.quality_score
        operator: gte
        value: 6.0
    next_step: human_approval

  - id: human_approval
    name: Human Approval
    type: human_approval
    output_key: approved
""",

    "requirement_only": """
id: requirement_only
name: Requirement Analysis Only
version: "1.0"
description: Analyze requirements and generate clarification questions
timeout_seconds: 1800
steps:
  - id: analyze
    name: Analyze Requirements
    type: agent
    agent_type: requirement_analysis
    output_key: requirement_spec
    timeout_seconds: 600
""",

    "code_review_pipeline": """
id: code_review_pipeline
name: Code Review Pipeline
version: "1.0"
description: Generate code and review it
timeout_seconds: 3600
steps:
  - id: generate
    name: Generate Code
    type: agent
    agent_type: code_generation
    output_key: code_output
    timeout_seconds: 900

  - id: review
    name: Review Code
    type: agent
    agent_type: code_review
    input_mapping:
      diff: code_output
    output_key: review_result
    timeout_seconds: 300
""",
}
