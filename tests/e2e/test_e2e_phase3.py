from __future__ import annotations

import threading

import pytest

from src.agents.base import AgentContext, AgentResult, AgentStatus
from src.agents.requirement import RequirementAnalysisAgent
from src.agents.codegen import CodeGenerationAgent
from src.agents.testgen import TestGenerationAgent
from src.agents.review import CodeReviewAgent
from src.agents.collaboration import CollaborationAgent
from src.collaboration.conflict import ConflictDetector
from src.collaboration.handoff import HandoffManager
from src.collaboration.scheduler import TimezoneAwareScheduler
from src.collaboration.notifier import NotificationRouter
from src.infra.lock import DistributedLockManager, LockMode
from src.infra.events import EventBus
from src.mcp.server import MCPServer, MCPMethod, MCPRequest
from src.rag.pipeline import CrossRegionSync, DocumentType, KnowledgeDocument, RAGPipeline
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
    Requirement,
    RequirementType,
    TDDDocument,
    TDDMetadata,
)
from src.workflow.engine import (
    GateCondition,
    GateOperator,
    StepType,
    WorkflowDefinition,
    WorkflowEngine,
    WorkflowStatus,
    WorkflowStep,
)


def _make_prd() -> PRDDocument:
    return PRDDocument(
        metadata=PRDMetadata(id="PRD-e2e3-001", title="E2E Phase3 PRD", author="tester"),
        background=Background(
            business_context="Full pipeline test",
            user_scenario="Developer uses AI-driven workflow",
        ),
        requirements=[
            Requirement(
                id="REQ-1",
                title="User management",
                type=RequirementType.FUNCTIONAL,
                description="CRUD operations for users",
                acceptance_criteria=[
                    AcceptanceCriterion(criterion="Create user works"),
                    AcceptanceCriterion(criterion="Delete user works"),
                ],
                estimated_effort=Effort.M,
            ),
        ],
        data_models=[
            DataModel(name="User", fields=[
                DataModelField(name="id", type="str"),
                DataModelField(name="email", type="str"),
            ]),
        ],
    )


def _make_tdd() -> TDDDocument:
    return TDDDocument(
        metadata=TDDMetadata(id="TDD-e2e3-001", title="E2E Phase3 TDD", author="tester"),
        architecture=Architecture(
            components=[
                Component(name="UserService", responsibility="User CRUD", tech_stack="python"),
            ],
        ),
    )


class TestFullSystemIntegration:
    def test_workflow_with_rag_and_mcp(self):
        rag = RAGPipeline()
        rag.index_document(KnowledgeDocument(
            title="Python Best Practices",
            content="Use type hints and docstrings. Follow PEP 8 style guide.",
            doc_type=DocumentType.BEST_PRACTICE,
            region="default",
        ))
        rag.index_document(KnowledgeDocument(
            title="Security Checklist",
            content="Never hardcode passwords. Always validate inputs. Use parameterized queries.",
            doc_type=DocumentType.BEST_PRACTICE,
            region="default",
        ))

        mcp = MCPServer(rag_pipeline=rag)
        search_req = MCPRequest(
            method=MCPMethod.TOOLS_CALL,
            params={
                "name": "knowledge_search",
                "arguments": {"query": "Python best practices", "top_k": 3},
            },
        )
        search_resp = mcp.handle_request(search_req)
        assert search_resp.error is None
        assert len(search_resp.result["content"]) > 0

        engine = WorkflowEngine()
        engine.register_agent("requirement_analysis", RequirementAnalysisAgent())
        engine.register_agent("code_generation", CodeGenerationAgent())
        engine.register_agent("code_review", CodeReviewAgent())

        wf = WorkflowDefinition(
            id="full-system-pipeline",
            name="Full System Pipeline",
            steps=[
                WorkflowStep(
                    id="analyze",
                    name="Analyze Requirements",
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
        engine.register_definition(wf)

        result = engine.execute("full-system-pipeline", {
            "prd": _make_prd(),
            "tdd": _make_tdd(),
            "code_summary": "def create_user(email): pass\ndef delete_user(id): pass",
        })
        assert result.status == WorkflowStatus.COMPLETED
        assert "spec" in result.context
        assert "code" in result.context
        assert "review" in result.context

    def test_cross_region_pipeline_with_sync(self):
        ap_rag = RAGPipeline()
        eu_rag = RAGPipeline()
        us_rag = RAGPipeline()

        sync = CrossRegionSync()
        sync.register_region("ap-east", ap_rag)
        sync.register_region("eu-west", eu_rag)
        sync.register_region("us-west", us_rag)

        doc = KnowledgeDocument(
            title="Architecture Guide",
            content="Use microservice architecture for scalability",
            doc_type=DocumentType.BEST_PRACTICE,
            region="ap-east",
        )
        ap_rag.index_document(doc)
        sync.sync_document(doc, "ap-east", ["eu-west", "us-west"])

        eu_results = eu_rag.search("microservice architecture")
        assert len(eu_results) > 0

        us_results = us_rag.search("microservice architecture")
        assert len(us_results) > 0

        lock_mgr = DistributedLockManager()
        lock1 = lock_mgr.acquire_lock("document", "PRD-e2e3-001", "agent-ap", LockMode.EXCLUSIVE)
        assert lock1.success

        req_agent = RequirementAnalysisAgent()
        prd = _make_prd()
        req_result = req_agent.run(prd, AgentContext(region="ap-east"))
        assert req_result.success

        lock_mgr.release_lock(lock1.lock_id, "agent-ap")

        handoff_mgr = HandoffManager()
        from src.collaboration.handoff import HandoffPackage
        pkg = HandoffPackage(
            task_id="task-cross-region",
            from_agent_or_user="agent-ap",
            from_region="ap-east",
            from_timezone="UTC+8",
            to_agent_or_user="agent-eu",
            to_region="eu-west",
            to_timezone="UTC+1",
            artifacts={"spec": "requirement-spec-v1"},
        )
        handoff_mgr.create_handoff(pkg)
        assert pkg is not None

        accepted = handoff_mgr.accept_handoff(pkg.id, "agent-eu", "Starting work")
        assert accepted is not None

    def test_mcp_prompt_with_workflow_context(self):
        rag = RAGPipeline()
        rag.index_document(KnowledgeDocument(
            title="Code Review Standards",
            content="All code must pass security review. No hardcoded secrets.",
            doc_type=DocumentType.BEST_PRACTICE,
        ))
        mcp = MCPServer(rag_pipeline=rag)

        prompt_req = MCPRequest(
            method=MCPMethod.PROMPTS_GET,
            params={
                "name": "code_review_with_context",
                "arguments": {"code": "password = 'admin123'", "language": "python"},
            },
        )
        prompt_resp = mcp.handle_request(prompt_req)
        assert prompt_resp.error is None
        messages = prompt_resp.result["messages"]
        assert len(messages) > 0
        assert "admin123" in messages[0]["content"]["text"]


class TestDistributedWorkflowWithLocks:
    def test_workflow_with_lock_protection(self):
        lock_mgr = DistributedLockManager()
        engine = WorkflowEngine()
        engine.register_agent("requirement_analysis", RequirementAnalysisAgent())
        engine.register_definition(WorkflowDefinition(
            id="locked-workflow",
            name="Locked",
            steps=[
                WorkflowStep(
                    id="analyze",
                    name="Analyze",
                    type=StepType.AGENT,
                    agent_type="requirement_analysis",
                    input_mapping={"input_data": "prd"},
                    output_key="spec",
                ),
            ],
        ))

        lock = lock_mgr.acquire_lock("workflow", "locked-workflow", "orchestrator", LockMode.EXCLUSIVE)
        assert lock.success

        result = engine.execute("locked-workflow", {"prd": _make_prd()})
        assert result.status == WorkflowStatus.COMPLETED

        lock_mgr.release_lock(lock.lock_id, "orchestrator")

    def test_concurrent_workflows_with_separate_locks(self):
        lock_mgr = DistributedLockManager()
        engine = WorkflowEngine()
        engine.register_agent("requirement_analysis", RequirementAnalysisAgent())
        engine.register_definition(WorkflowDefinition(
            id="concurrent-wf",
            name="Concurrent",
            steps=[
                WorkflowStep(
                    id="analyze",
                    name="Analyze",
                    type=StepType.AGENT,
                    agent_type="requirement_analysis",
                    input_mapping={"input_data": "prd"},
                    output_key="spec",
                ),
            ],
        ))

        results: list = []
        errors: list = []

        def run_workflow(idx: int) -> None:
            lock = lock_mgr.acquire_lock("workflow", f"wf-{idx}", f"runner-{idx}")
            if lock.success:
                try:
                    result = engine.execute("concurrent-wf", {"prd": _make_prd()})
                    results.append(result)
                finally:
                    lock_mgr.release_lock(lock.lock_id, f"runner-{idx}")
            else:
                errors.append(f"Runner {idx} could not acquire lock")

        threads = [threading.Thread(target=run_workflow, args=(i,)) for i in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(results) == 3
        assert all(r.status == WorkflowStatus.COMPLETED for r in results)


class TestEventDrivenIntegration:
    def test_events_across_workflow_and_agents(self):
        event_bus = EventBus()
        events: list = []
        event_bus.subscribe("WorkflowStarted", lambda e: events.append(e))
        event_bus.subscribe("WorkflowCompleted", lambda e: events.append(e))
        event_bus.subscribe("AgentCompleted", lambda e: events.append(e))

        event_bus.publish(event_bus.create_event(
            event_type="WorkflowStarted",
            source="orchestrator",
            payload={"workflow_id": "test-wf"},
        ))

        engine = WorkflowEngine()
        engine.register_agent("requirement_analysis", RequirementAnalysisAgent())
        engine.register_definition(WorkflowDefinition(
            id="event-wf",
            name="Event",
            steps=[
                WorkflowStep(
                    id="analyze",
                    name="Analyze",
                    type=StepType.AGENT,
                    agent_type="requirement_analysis",
                    input_mapping={"input_data": "prd"},
                    output_key="spec",
                ),
            ],
        ))
        result = engine.execute("event-wf", {"prd": _make_prd()})
        assert result.status == WorkflowStatus.COMPLETED

        event_bus.publish(event_bus.create_event(
            event_type="WorkflowCompleted",
            source="orchestrator",
            payload={"workflow_id": "test-wf", "status": "completed"},
        ))

        assert len(events) == 2
        assert events[0].event_type == "WorkflowStarted"
        assert events[1].event_type == "WorkflowCompleted"


class TestMCPKnowledgeIntegration:
    def test_mcp_index_and_search_workflow(self):
        rag = RAGPipeline()
        mcp = MCPServer(rag_pipeline=rag)

        docs = [
            {"title": "API Design Guide", "content": "RESTful API design principles", "doc_type": "best_practice"},
            {"title": "Database Patterns", "content": "Use repository pattern for data access", "doc_type": "best_practice"},
            {"title": "Security Standards", "content": "Implement OAuth2 for authentication", "doc_type": "best_practice"},
        ]
        for d in docs:
            index_req = MCPRequest(
                method=MCPMethod.TOOLS_CALL,
                params={"name": "knowledge_index", "arguments": d},
            )
            resp = mcp.handle_request(index_req)
            assert resp.error is None

        stats_req = MCPRequest(
            method=MCPMethod.TOOLS_CALL,
            params={"name": "knowledge_stats", "arguments": {}},
        )
        stats_resp = mcp.handle_request(stats_req)
        assert stats_resp.error is None
        assert "3" in stats_resp.result["content"][0]["text"]

        search_req = MCPRequest(
            method=MCPMethod.TOOLS_CALL,
            params={"name": "knowledge_search", "arguments": {"query": "API design", "top_k": 2}},
        )
        search_resp = mcp.handle_request(search_req)
        assert search_resp.error is None
        assert len(search_resp.result["content"]) > 0

    def test_mcp_resource_read(self):
        rag = RAGPipeline()
        rag.index_document(KnowledgeDocument(title="Test", content="Content"))
        mcp = MCPServer(rag_pipeline=rag)

        req = MCPRequest(
            method=MCPMethod.RESOURCES_READ,
            params={"uri": "knowledge://stats"},
        )
        resp = mcp.handle_request(req)
        assert resp.error is None
        assert "total_documents" in resp.result["contents"][0]["text"]


class TestCollaborationWithWorkflow:
    def test_collaboration_agent_in_workflow(self):
        collab = CollaborationAgent()
        engine = WorkflowEngine()
        engine.register_agent("collaboration", collab)
        engine.register_agent("requirement_analysis", RequirementAnalysisAgent())

        wf = WorkflowDefinition(
            id="collab-workflow",
            name="Collaboration Workflow",
            steps=[
                WorkflowStep(
                    id="coordinate",
                    name="Coordinate Task",
                    type=StepType.AGENT,
                    agent_type="collaboration",
                    output_key="coordination",
                ),
                WorkflowStep(
                    id="analyze",
                    name="Analyze",
                    type=StepType.AGENT,
                    agent_type="requirement_analysis",
                    input_mapping={"input_data": "prd"},
                    output_key="spec",
                ),
            ],
        )
        engine.register_definition(wf)

        result = engine.execute("collab-workflow", {
            "prd": _make_prd(),
            "action": "coordinate_task",
            "resource_type": "document",
            "resource_id": "doc-001",
        })
        assert result.status == WorkflowStatus.COMPLETED


class TestEndToEndMetrics:
    def test_full_pipeline_collects_metrics(self):
        rag = RAGPipeline()
        mcp = MCPServer(rag_pipeline=rag)

        index_req = MCPRequest(
            method=MCPMethod.TOOLS_CALL,
            params={
                "name": "knowledge_index",
                "arguments": {
                    "title": "Test Guide",
                    "content": "Best practices for software development",
                    "doc_type": "best_practice",
                },
            },
        )
        mcp.handle_request(index_req)

        engine = WorkflowEngine()
        engine.register_agent("requirement_analysis", RequirementAnalysisAgent())
        engine.register_agent("code_generation", CodeGenerationAgent())
        engine.register_agent("code_review", CodeReviewAgent())

        wf = WorkflowDefinition(
            id="metrics-pipeline",
            name="Metrics Pipeline",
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
                    name="Generate",
                    type=StepType.AGENT,
                    agent_type="code_generation",
                    input_mapping={"tdd": "tdd"},
                    output_key="code",
                ),
                WorkflowStep(
                    id="review",
                    name="Review",
                    type=StepType.AGENT,
                    agent_type="code_review",
                    input_mapping={"diff": "code_summary"},
                    output_key="review",
                ),
            ],
        )
        engine.register_definition(wf)

        result = engine.execute("metrics-pipeline", {
            "prd": _make_prd(),
            "tdd": _make_tdd(),
            "code_summary": "def create_user(): pass",
        })
        assert result.status == WorkflowStatus.COMPLETED
        assert result.duration_seconds >= 0
        assert len(result.step_results) > 0

        rag_stats = rag.get_stats()
        assert rag_stats.total_documents >= 1
