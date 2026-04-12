from __future__ import annotations

import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.metrics.alerting import AlertManager, AlertSeverity, AlertStatus, HealthChecker
from src.metrics.collector import MetricEventType, MetricsCollector
from src.metrics.engine import MetricPeriod, MetricsEngine

try:
    from fastapi import Depends, FastAPI, HTTPException, Query
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.staticfiles import StaticFiles
    from pydantic import BaseModel as FastAPIModel
except ImportError:
    FastAPI = None


class DocumentInput(FastAPIModel if FastAPI is not None else object):
    document_type: str
    data: dict[str, Any]


class AgentRunInput(FastAPIModel if FastAPI is not None else object):
    agent_type: str
    input_data: Any = None
    context: dict[str, Any] | None = None


class AdaptDocumentInput(FastAPIModel if FastAPI is not None else object):
    source_format: str
    content: str = ""


class WorkflowRunInput(FastAPIModel if FastAPI is not None else object):
    workflow_id: str
    initial_context: dict[str, Any] | None = None


class LLMConfigInput(FastAPIModel if FastAPI is not None else object):
    provider: str = "anthropic"
    api_key: str = ""
    model: str = ""
    base_url: str = ""


class _ThreadSafeDocStore:
    def __init__(self, max_docs: int = 10000):
        self._store: dict[str, dict[str, Any]] = {}
        self._max = max_docs
        self._lock = threading.Lock()

    def put(self, doc_id: str, entry: dict[str, Any]) -> None:
        with self._lock:
            if len(self._store) >= self._max:
                oldest_key = next(iter(self._store))
                del self._store[oldest_key]
            self._store[doc_id] = entry

    def get(self, doc_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self._store.get(doc_id)

    def list_all(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._store.values())

    def __contains__(self, doc_id: str) -> bool:
        with self._lock:
            return doc_id in self._store

    def __len__(self) -> int:
        with self._lock:
            return len(self._store)


def create_app() -> Any:
    if FastAPI is None:
        raise ImportError("fastapi is required: pip install ai-rnd-system[infra]")

    from src.api.deps import get_alert_manager, get_collector, get_engine, get_health_checker

    app = FastAPI(
        title="AI-Driven R&D System API",
        description="AI驱动的全流程研发体系 API",
        version="0.1.0",
    )

    cors_origins = os.environ.get(
        "CORS_ORIGINS",
        "http://localhost:3000,http://localhost:5173",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in cors_origins.split(",")],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    doc_store = _ThreadSafeDocStore()

    @app.get("/api/v1/health")
    def health_check(
        checker: HealthChecker = Depends(get_health_checker),
    ) -> dict[str, Any]:
        results = checker.check_all()
        all_healthy = all(r.healthy for r in results)
        return {
            "status": "healthy" if all_healthy else "degraded",
            "components": [r.to_dict() for r in results],
            "timestamp": datetime.now(UTC).isoformat(),
        }

    @app.get("/api/v1/metrics/snapshot")
    def get_metrics_snapshot(
        period: str = Query("day", enum=["hour", "day", "week", "month", "quarter"]),
        engine: MetricsEngine = Depends(get_engine),
    ) -> dict[str, Any]:
        mp = MetricPeriod(period)
        snapshot = engine.compute(mp)
        return snapshot.to_dict()

    @app.get("/api/v1/metrics/trend")
    def get_metrics_trend(
        metric_path: str = Query(..., description="e.g. efficiency.code_adoption_rate"),
        periods: int = Query(7, ge=1, le=90),
        period: str = Query("day", enum=["hour", "day", "week", "month"]),
        engine: MetricsEngine = Depends(get_engine),
    ) -> list[dict[str, Any]]:
        mp = MetricPeriod(period)
        return engine.compute_trend(metric_path, periods, mp)

    @app.get("/api/v1/metrics/events")
    def get_metrics_events(
        event_type: str | None = None,
        region: str | None = None,
        tenant_id: str | None = None,
        limit: int = Query(100, ge=1, le=1000),
        collector: MetricsCollector = Depends(get_collector),
    ) -> list[dict[str, Any]]:
        et = MetricEventType(event_type) if event_type else None
        events = collector.get_events(
            event_type=et, region=region, tenant_id=tenant_id, limit=limit,
        )
        return [e.to_dict() for e in events]

    @app.post("/api/v1/metrics/events")
    def record_metric_event(
        event_type: str,
        data: dict[str, Any] | None = None,
        source: str = "",
        region: str = "default",
        tenant_id: str = "",
        user_id: str = "",
        agent_id: str = "",
        agent_type: str = "",
        workflow_id: str = "",
        task_id: str = "",
        document_id: str = "",
        document_type: str = "",
        collector: MetricsCollector = Depends(get_collector),
    ) -> dict[str, Any]:
        try:
            et = MetricEventType(event_type)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"Unknown event type: {event_type}",
            ) from None
        event = collector.record_event(
            et, source=source, region=region, tenant_id=tenant_id,
            user_id=user_id, agent_id=agent_id, agent_type=agent_type,
            workflow_id=workflow_id, task_id=task_id,
            document_id=document_id, document_type=document_type,
            data=data or {},
        )
        return {"status": "recorded", "event": event.to_dict()}

    @app.get("/api/v1/metrics/event-counts")
    def get_event_counts(
        collector: MetricsCollector = Depends(get_collector),
    ) -> dict[str, int]:
        return collector.get_event_type_counts()

    @app.get("/api/v1/alerts")
    def get_alerts(
        status: str | None = None,
        severity: str | None = None,
        limit: int = Query(100, ge=1, le=1000),
        manager: AlertManager = Depends(get_alert_manager),
    ) -> list[dict[str, Any]]:
        s = AlertStatus(status) if status else None
        sev = AlertSeverity(severity) if severity else None
        alerts = manager.get_alerts(status=s, severity=sev, limit=limit)
        return [a.to_dict() for a in alerts]

    @app.get("/api/v1/alerts/active")
    def get_active_alerts(
        manager: AlertManager = Depends(get_alert_manager),
    ) -> list[dict[str, Any]]:
        alerts = manager.get_active_alerts()
        return [a.to_dict() for a in alerts]

    @app.get("/api/v1/alerts/summary")
    def get_alert_summary(
        manager: AlertManager = Depends(get_alert_manager),
    ) -> dict[str, Any]:
        counts = manager.get_alert_counts_by_severity()
        return {
            "total_active": sum(counts.values()),
            "by_severity": counts,
        }

    @app.post("/api/v1/alerts/{alert_id}/acknowledge")
    def acknowledge_alert(
        alert_id: str,
        manager: AlertManager = Depends(get_alert_manager),
    ) -> dict[str, str]:
        success = manager.acknowledge_alert(alert_id)
        if not success:
            raise HTTPException(status_code=404, detail="Alert not found or not active")
        return {"status": "acknowledged"}

    @app.post("/api/v1/alerts/{alert_id}/resolve")
    def resolve_alert(
        alert_id: str,
        manager: AlertManager = Depends(get_alert_manager),
    ) -> dict[str, str]:
        success = manager.resolve_alert(alert_id)
        if not success:
            raise HTTPException(status_code=404, detail="Alert not found or not active")
        return {"status": "resolved"}

    @app.get("/api/v1/alerts/rules")
    def get_alert_rules(
        manager: AlertManager = Depends(get_alert_manager),
    ) -> list[dict[str, Any]]:
        rules = manager.get_rules()
        return [
            {
                "id": r.id,
                "name": r.name,
                "metric_path": r.metric_path,
                "operator": r.operator.value,
                "threshold": r.threshold,
                "severity": r.severity.value,
                "category": r.category.value,
                "description": r.description,
                "enabled": r.enabled,
            }
            for r in rules
        ]

    @app.post("/api/v1/alerts/evaluate")
    def evaluate_alerts(
        manager: AlertManager = Depends(get_alert_manager),
    ) -> list[dict[str, Any]]:
        new_alerts = manager.evaluate()
        return [a.to_dict() for a in new_alerts]

    @app.post("/api/v1/documents")
    def create_document(doc: DocumentInput) -> dict[str, Any]:
        from src.uds.models import parse_uds_document
        from src.uds.validator import UDSValidator
        try:
            uds_doc = parse_uds_document(doc.data)
        except Exception as e:
            raise HTTPException(
                status_code=400, detail=f"Invalid document: {e}",
            ) from e
        validator = UDSValidator()
        result = validator.validate(doc.data)
        if not result.is_valid:
            error_msgs = [e.message for e in result.errors]
            raise HTTPException(
                status_code=400, detail={"errors": error_msgs},
            )
        doc_id = uds_doc.metadata.id
        doc_store.put(doc_id, {
            "document_type": doc.document_type,
            "data": doc.data,
            "created_at": datetime.now(UTC).isoformat(),
        })
        collector = get_collector()
        collector.record_event(
            MetricEventType.DOCUMENT_CREATED,
            source="api",
            document_id=doc_id,
            document_type=doc.document_type,
            data={"uds_compliant": True},
        )
        return {"id": doc_id, "document_type": doc.document_type, "status": "created"}

    @app.get("/api/v1/documents")
    def list_documents(
        type: str | None = None,
        status: str | None = None,
        limit: int = Query(20, ge=1, le=100),
        offset: int = Query(0, ge=0),
    ) -> list[dict[str, Any]]:
        docs = doc_store.list_all()
        if type:
            docs = [d for d in docs if d["document_type"] == type]
        return docs[offset:offset + limit]

    @app.get("/api/v1/documents/{document_id}")
    def get_document(document_id: str) -> dict[str, Any]:
        entry = doc_store.get(document_id)
        if entry is None:
            raise HTTPException(status_code=404, detail="Document not found")
        return entry

    @app.post("/api/v1/documents/{document_id}/validate")
    def validate_document(document_id: str) -> dict[str, Any]:
        entry = doc_store.get(document_id)
        if entry is None:
            raise HTTPException(status_code=404, detail="Document not found")
        from src.uds.validator import UDSValidator
        validator = UDSValidator()
        result = validator.validate(entry["data"])
        return {
            "is_valid": result.is_valid,
            "errors": [e.message for e in result.errors],
            "warnings": [w.message for w in result.warnings],
        }

    @app.post("/api/v1/documents/adapt")
    def adapt_document(input: AdaptDocumentInput) -> dict[str, Any]:
        from src.adapters.confluence import ConfluenceAdapter
        from src.adapters.jira import JiraAdapter
        from src.adapters.markdown import MarkdownAdapter
        from src.adapters.office import OfficeAdapter
        adapters = {
            "markdown": MarkdownAdapter,
            "confluence": ConfluenceAdapter,
            "office": OfficeAdapter,
            "jira": JiraAdapter,
        }
        adapter_cls = adapters.get(input.source_format)
        if not adapter_cls:
            raise HTTPException(status_code=400, detail=f"Unknown format: {input.source_format}")
        if not input.content:
            raise HTTPException(status_code=400, detail="Content cannot be empty")
        adapter = adapter_cls()
        try:
            uds_doc, validation = adapter.adapt(input.content)
            collector = get_collector()
            doc_type = uds_doc.document_type if uds_doc else "unknown"
            collector.record_event(
                MetricEventType.DOCUMENT_CREATED,
                source="api_adapter",
                document_type=doc_type,
                data={"uds_compliant": validation.is_valid, "source_format": input.source_format},
            )
            return {
                "document_type": doc_type,
                "is_valid": validation.is_valid,
                "errors": [e.message for e in validation.errors],
                "warnings": [w.message for w in validation.warnings],
            }
        except Exception as e:
            raise HTTPException(
                status_code=400, detail=f"Adaptation failed: {e}",
            ) from e

    @app.post("/api/v1/agents/run")
    def run_agent(input: AgentRunInput) -> dict[str, Any]:
        from src.agents.base import AgentContext
        from src.agents.codegen import CodeGenerationAgent
        from src.agents.collaboration import CollaborationAgent
        from src.agents.requirement import RequirementAnalysisAgent
        from src.agents.review import CodeReviewAgent
        from src.agents.testgen import TestGenerationAgent
        agent_map = {
            "requirement_analysis": RequirementAnalysisAgent,
            "code_generation": CodeGenerationAgent,
            "test_generation": TestGenerationAgent,
            "code_review": CodeReviewAgent,
            "collaboration": CollaborationAgent,
        }
        agent_cls = agent_map.get(input.agent_type)
        if not agent_cls:
            raise HTTPException(status_code=400, detail=f"Unknown agent type: {input.agent_type}")
        agent = agent_cls(metrics_collector=get_collector())
        ctx_data = input.context or {}
        ctx = AgentContext(
            region=ctx_data.get("region", "default"),
            tenant_id=ctx_data.get("tenant_id", ""),
            user_id=ctx_data.get("user_id", ""),
        )
        result = agent.run(input.input_data, ctx)
        return {
            "success": result.success,
            "agent_id": result.agent_id,
            "agent_type": result.agent_type,
            "task_id": result.task_id,
            "output": result.output,
            "errors": result.errors,
            "duration_seconds": result.duration_seconds,
            "llm_used": result.llm_used,
            "token_usage": result.token_usage,
        }

    @app.get("/api/v1/agents/types")
    def list_agent_types() -> list[dict[str, str]]:
        return [
            {"type": "orchestrator", "description": "智能协调者（推荐入口）"},
            {"type": "requirement_analysis", "description": "需求分析Agent"},
            {"type": "code_generation", "description": "代码生成Agent"},
            {"type": "test_generation", "description": "测试生成Agent"},
            {"type": "code_review", "description": "代码审查Agent"},
            {"type": "collaboration", "description": "协作Agent"},
        ]

    @app.post("/api/v1/pipeline/run")
    def run_pipeline(input: dict[str, Any]) -> dict[str, Any]:
        from src.agents.base import AgentContext
        from src.agents.orchestrator import OrchestratorAgent

        orchestrator = OrchestratorAgent(
            llm_client=None,
            metrics_collector=get_collector(),
        )
        ctx = AgentContext(
            region=input.get("region", "default"),
            tenant_id=input.get("tenant_id", ""),
            user_id=input.get("user_id", ""),
        )
        result = orchestrator.run(input, ctx)
        output = result.output
        if hasattr(output, "to_dict"):
            output = output.to_dict()
        elif hasattr(output, "__dataclass_fields__"):
            from dataclasses import asdict
            output = asdict(output)
        return {
            "success": result.success,
            "output": output,
            "errors": result.errors,
            "duration_seconds": result.duration_seconds,
            "llm_used": result.llm_used,
            "token_usage": result.token_usage,
        }

    @app.get("/api/v1/llm/status")
    def get_llm_status() -> dict[str, Any]:
        from src.infra.llm_client import get_default_llm_client
        client = get_default_llm_client()
        return client.get_stats()

    @app.post("/api/v1/llm/configure")
    def configure_llm(input: LLMConfigInput) -> dict[str, Any]:
        if not input.api_key:
            raise HTTPException(status_code=400, detail="api_key is required")
        from src.infra.llm_client import configure_llm as _configure
        client = _configure(input.provider, input.api_key, input.model, input.base_url)
        return {
            "configured": True,
            "provider": client._config.provider,
            "model": client._config.model,
            "available": client.is_available(),
        }

    @app.post("/api/v1/workflows/run")
    def run_workflow(input: WorkflowRunInput) -> dict[str, Any]:
        from src.agents.codegen import CodeGenerationAgent
        from src.agents.collaboration import CollaborationAgent
        from src.agents.requirement import RequirementAnalysisAgent
        from src.agents.review import CodeReviewAgent
        from src.agents.testgen import TestGenerationAgent
        from src.workflow.engine import STANDARD_WORKFLOWS, WorkflowEngine
        engine = WorkflowEngine(metrics_collector=get_collector())
        engine.register_agent(
            "requirement_analysis",
            RequirementAnalysisAgent(metrics_collector=get_collector()),
        )
        engine.register_agent(
            "code_generation",
            CodeGenerationAgent(metrics_collector=get_collector()),
        )
        engine.register_agent(
            "test_generation",
            TestGenerationAgent(metrics_collector=get_collector()),
        )
        engine.register_agent(
            "code_review",
            CodeReviewAgent(metrics_collector=get_collector()),
        )
        engine.register_agent(
            "collaboration",
            CollaborationAgent(metrics_collector=get_collector()),
        )
        for _wf_id, yaml_str in STANDARD_WORKFLOWS.items():
            wf_def = engine.load_definition_from_yaml(yaml_str)
            engine.register_definition(wf_def)
        execution = engine.execute(input.workflow_id, input.initial_context)
        return {
            "execution_id": execution.id,
            "workflow_id": execution.workflow_id,
            "status": execution.status.value,
            "duration_seconds": execution.duration_seconds,
            "error": execution.error,
            "step_results": {k: str(v) for k, v in execution.step_results.items()},
        }

    @app.get("/api/v1/workflows/templates")
    def list_workflow_templates() -> list[dict[str, str]]:
        from src.workflow.engine import STANDARD_WORKFLOWS, WorkflowEngine
        templates = []
        for wf_id, yaml_str in STANDARD_WORKFLOWS.items():
            engine_tmp = WorkflowEngine()
            wf_def = engine_tmp.load_definition_from_yaml(yaml_str)
            templates.append({
                "id": wf_id,
                "name": wf_def.name,
                "description": f"{len(wf_def.steps)} steps",
            })
        return templates

    frontend_dist = Path(__file__).parent.parent.parent / "frontend" / "dist"
    if frontend_dist.is_dir():
        app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")

    return app
