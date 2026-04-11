from datetime import datetime, timedelta, timezone

from src.agents.base import AgentContext, AgentResult, AgentStatus, BaseAgent
from src.agents.requirement import RequirementAnalysisAgent
from src.agents.codegen import CodeGenerationAgent
from src.agents.review import CodeReviewAgent
from src.metrics.collector import MetricEventType, MetricsCollector
from src.metrics.engine import MetricsEngine
from src.workflow.engine import WorkflowEngine


class _SimpleAgent(BaseAgent):
    agent_type = "simple"

    def process(self, input_data, context):
        return AgentResult(success=True, output={"result": "ok"})


class TestAgentMetricsIntegration:
    def test_agent_emits_started_event(self):
        collector = MetricsCollector()
        agent = RequirementAnalysisAgent(metrics_collector=collector)
        agent.run("Build a user login system")
        events = collector.get_events(event_type=MetricEventType.AGENT_TASK_STARTED)
        assert len(events) == 1
        assert events[0].agent_type == "requirement_analysis"

    def test_agent_emits_completed_event_on_success(self):
        collector = MetricsCollector()
        agent = _SimpleAgent(metrics_collector=collector)
        result = agent.run("test input")
        assert result.success
        events = collector.get_events(event_type=MetricEventType.AGENT_TASK_COMPLETED)
        assert len(events) == 1

    def test_agent_emits_failed_event_on_exception(self):
        collector = MetricsCollector()

        class FailingAgent(BaseAgent):
            agent_type = "failing"

            def process(self, input_data, context):
                raise RuntimeError("Intentional failure")

        agent = FailingAgent(metrics_collector=collector)
        result = agent.run("test input")
        assert result.success is False
        events = collector.get_events(event_type=MetricEventType.AGENT_TASK_FAILED)
        assert len(events) == 1
        assert "Intentional failure" in events[0].data.get("errors", [])[0]

    def test_agent_context_propagated_to_metrics(self):
        collector = MetricsCollector()
        agent = _SimpleAgent(metrics_collector=collector)
        ctx = AgentContext(
            region="ap-east",
            tenant_id="tenant-1",
            user_id="user-1",
        )
        agent.run("test input", ctx)
        events = collector.get_events(event_type=MetricEventType.AGENT_TASK_STARTED)
        assert events[0].region == "ap-east"
        assert events[0].tenant_id == "tenant-1"
        assert events[0].user_id == "user-1"

    def test_multiple_agents_share_collector(self):
        collector = MetricsCollector()
        req_agent = RequirementAnalysisAgent(metrics_collector=collector)
        code_agent = CodeGenerationAgent(metrics_collector=collector)
        req_agent.run("Build a user login system")
        code_agent.run("Generate code for user login")
        started = collector.get_events(event_type=MetricEventType.AGENT_TASK_STARTED)
        assert len(started) == 2
        types = {e.agent_type for e in started}
        assert "requirement_analysis" in types
        assert "code_generation" in types

    def test_agent_metrics_feed_engine(self):
        collector = MetricsCollector()
        agent = CodeGenerationAgent(metrics_collector=collector)
        agent.run("Generate a REST API for users")
        engine = MetricsEngine(collector)
        snapshot = engine.compute()
        assert snapshot is not None

    def test_agent_without_collector_uses_default(self):
        agent = RequirementAnalysisAgent()
        result = agent.run("Build a system")
        assert result is not None
        from src.metrics.collector import get_default_collector
        events = get_default_collector().get_events(event_type=MetricEventType.AGENT_TASK_STARTED)
        assert len(events) >= 1


class TestWorkflowMetricsIntegration:
    def test_workflow_emits_started_event(self):
        collector = MetricsCollector()
        engine = WorkflowEngine(metrics_collector=collector)
        from src.workflow.engine import WorkflowDefinition, WorkflowStep, StepType
        wf = WorkflowDefinition(
            id="test-wf",
            name="Test Workflow",
            steps=[
                WorkflowStep(id="s1", name="Step 1", type=StepType.AGENT, agent_type="simple"),
            ],
        )
        engine.register_definition(wf)
        engine.register_agent("simple", _SimpleAgent(metrics_collector=collector))
        engine.execute("test-wf")
        events = collector.get_events(event_type=MetricEventType.WORKFLOW_STARTED)
        assert len(events) == 1
        assert events[0].workflow_id == "test-wf"

    def test_workflow_emits_completed_event(self):
        collector = MetricsCollector()
        engine = WorkflowEngine(metrics_collector=collector)
        from src.workflow.engine import WorkflowDefinition, WorkflowStep, StepType
        wf = WorkflowDefinition(
            id="test-wf-2",
            name="Test Workflow 2",
            steps=[
                WorkflowStep(id="s1", name="Step 1", type=StepType.AGENT, agent_type="simple"),
            ],
        )
        engine.register_definition(wf)
        engine.register_agent("simple", _SimpleAgent(metrics_collector=collector))
        engine.execute("test-wf-2")
        events = collector.get_events(event_type=MetricEventType.WORKFLOW_COMPLETED)
        assert len(events) == 1

    def test_workflow_step_emits_completed_event(self):
        collector = MetricsCollector()
        engine = WorkflowEngine(metrics_collector=collector)
        from src.workflow.engine import WorkflowDefinition, WorkflowStep, StepType
        wf = WorkflowDefinition(
            id="test-wf-3",
            name="Test Workflow 3",
            steps=[
                WorkflowStep(id="s1", name="Step 1", type=StepType.AGENT, agent_type="simple"),
            ],
        )
        engine.register_definition(wf)
        engine.register_agent("simple", _SimpleAgent(metrics_collector=collector))
        engine.execute("test-wf-3")
        step_events = collector.get_events(event_type=MetricEventType.WORKFLOW_STEP_COMPLETED)
        assert len(step_events) >= 1
        assert step_events[0].data.get("step_id") == "s1"

    def test_workflow_and_agent_metrics_combined(self):
        collector = MetricsCollector()
        engine = WorkflowEngine(metrics_collector=collector)
        from src.workflow.engine import WorkflowDefinition, WorkflowStep, StepType
        wf = WorkflowDefinition(
            id="combined-wf",
            name="Combined Test",
            steps=[
                WorkflowStep(id="s1", name="Requirement", type=StepType.AGENT, agent_type="simple"),
            ],
        )
        engine.register_definition(wf)
        engine.register_agent("simple", _SimpleAgent(metrics_collector=collector))
        engine.execute("combined-wf")
        wf_started = collector.get_events(event_type=MetricEventType.WORKFLOW_STARTED)
        agent_started = collector.get_events(event_type=MetricEventType.AGENT_TASK_STARTED)
        step_completed = collector.get_events(event_type=MetricEventType.WORKFLOW_STEP_COMPLETED)
        wf_completed = collector.get_events(event_type=MetricEventType.WORKFLOW_COMPLETED)
        assert len(wf_started) == 1
        assert len(agent_started) >= 1
        assert len(step_completed) >= 1
        assert len(wf_completed) == 1

    def test_full_pipeline_metrics(self):
        collector = MetricsCollector()
        engine = MetricsEngine(collector)
        wf_engine = WorkflowEngine(metrics_collector=collector)
        from src.workflow.engine import WorkflowDefinition, WorkflowStep, StepType
        wf = WorkflowDefinition(
            id="full-pipeline",
            name="Full Pipeline",
            steps=[
                WorkflowStep(id="s1", name="Requirement", type=StepType.AGENT, agent_type="simple"),
            ],
        )
        wf_engine.register_definition(wf)
        wf_engine.register_agent("simple", _SimpleAgent(metrics_collector=collector))
        wf_engine.execute("full-pipeline")
        snapshot = engine.compute()
        assert snapshot is not None
        d = snapshot.to_dict()
        assert "efficiency" in d
