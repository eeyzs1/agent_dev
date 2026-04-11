from __future__ import annotations

import time
import uuid
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from src.metrics.collector import MetricEventType, MetricsCollector, get_default_collector


class AgentStatus(StrEnum):
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    WAITING_HUMAN = "waiting_human"


@dataclass
class AgentContext:
    task_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    workflow_id: str = ""
    correlation_id: str = ""
    region: str = "default"
    tenant_id: str = ""
    user_id: str = ""
    timeout_seconds: float = 300.0
    metadata: dict[str, Any] = field(default_factory=dict)
    parent_context: AgentContext | None = None


@dataclass
class AgentResult:
    success: bool
    agent_id: str = ""
    agent_type: str = ""
    task_id: str = ""
    output: Any = None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    metrics: dict[str, float] = field(default_factory=dict)
    started_at: float = 0.0
    completed_at: float = 0.0
    token_usage: dict[str, int] = field(default_factory=dict)
    status: AgentStatus = AgentStatus.COMPLETED

    @property
    def duration_seconds(self) -> float:
        if self.started_at and self.completed_at:
            return self.completed_at - self.started_at
        return 0.0


ToolCallable = Callable[..., Any]


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolCallable] = {}

    def register(self, name: str, func: ToolCallable) -> None:
        self._tools[name] = func

    def get(self, name: str) -> ToolCallable | None:
        return self._tools.get(name)

    def list_tools(self) -> list[str]:
        return list(self._tools.keys())

    def execute(self, name: str, **kwargs: Any) -> Any:
        tool = self._tools.get(name)
        if not tool:
            raise ValueError(f"Tool '{name}' not found")
        return tool(**kwargs)


class BaseAgent(ABC):
    agent_type: str = "base"
    description: str = ""

    def __init__(
        self,
        agent_id: str = "",
        llm_client: Any = None,
        tool_registry: ToolRegistry | None = None,
        metrics_collector: MetricsCollector | None = None,
    ) -> None:
        self.agent_id = agent_id or f"{self.agent_type}-{uuid.uuid4().hex[:8]}"
        self.llm_client = llm_client
        self.tools = tool_registry or ToolRegistry()
        self._metrics: MetricsCollector | None = metrics_collector
        self._status: AgentStatus = AgentStatus.IDLE
        self._context: AgentContext | None = None
        self._result: AgentResult | None = None

        self._register_default_tools()

    @property
    def status(self) -> AgentStatus:
        return self._status

    @property
    def context(self) -> AgentContext | None:
        return self._context

    def _register_default_tools(self) -> None:
        self.tools.register("read_document", self._tool_read_document)
        self.tools.register("search_history", self._tool_search_history)
        self.tools.register("emit_event", self._tool_emit_event)

    @abstractmethod
    def process(self, input_data: Any, context: AgentContext) -> AgentResult:
        pass

    def _emit_metric(
        self,
        event_type: MetricEventType,
        **kwargs: Any,
    ) -> None:
        collector = self._metrics or get_default_collector()
        collector.record_event(
            event_type,
            source=self.agent_id,
            agent_id=self.agent_id,
            agent_type=self.agent_type,
            **kwargs,
        )

    def run(self, input_data: Any, context: AgentContext | None = None) -> AgentResult:
        self._context = context or AgentContext()
        self._status = AgentStatus.RUNNING
        started_at = time.time()

        self._emit_metric(
            MetricEventType.AGENT_TASK_STARTED,
            task_id=self._context.task_id,
            workflow_id=self._context.workflow_id,
            region=self._context.region,
            tenant_id=self._context.tenant_id,
            user_id=self._context.user_id,
        )

        try:
            result = self.process(input_data, self._context)
            result.agent_id = self.agent_id
            result.agent_type = self.agent_type
            result.task_id = self._context.task_id
            result.started_at = started_at
            result.completed_at = time.time()
            result.status = AgentStatus.COMPLETED if result.success else AgentStatus.FAILED
            self._result = result
            self._status = result.status

            if result.success:
                self._emit_metric(
                    MetricEventType.AGENT_TASK_COMPLETED,
                    task_id=self._context.task_id,
                    workflow_id=self._context.workflow_id,
                    region=self._context.region,
                    tenant_id=self._context.tenant_id,
                    data={"duration_seconds": result.duration_seconds},
                )
            else:
                self._emit_metric(
                    MetricEventType.AGENT_TASK_FAILED,
                    task_id=self._context.task_id,
                    workflow_id=self._context.workflow_id,
                    region=self._context.region,
                    tenant_id=self._context.tenant_id,
                    data={"errors": result.errors, "duration_seconds": result.duration_seconds},
                )

            return result
        except Exception as e:
            self._status = AgentStatus.FAILED
            self._emit_metric(
                MetricEventType.AGENT_TASK_FAILED,
                task_id=self._context.task_id,
                workflow_id=self._context.workflow_id,
                region=self._context.region,
                tenant_id=self._context.tenant_id,
                data={"errors": [str(e)]},
            )
            return AgentResult(
                success=False,
                agent_id=self.agent_id,
                agent_type=self.agent_type,
                task_id=self._context.task_id,
                errors=[str(e)],
                started_at=started_at,
                completed_at=time.time(),
                status=AgentStatus.FAILED,
            )

    def pause(self) -> None:
        if self._status == AgentStatus.RUNNING:
            self._status = AgentStatus.PAUSED

    def resume(self) -> None:
        if self._status == AgentStatus.PAUSED:
            self._status = AgentStatus.RUNNING

    def _tool_read_document(self, document_id: str = "", **kwargs: Any) -> dict[str, Any]:
        return {"document_id": document_id, "status": "mock_read"}

    def _tool_search_history(self, query: str = "", **kwargs: Any) -> list[dict[str, Any]]:
        return [{"query": query, "results": []}]

    def _tool_emit_event(
        self,
        event_type: str = "",
        payload: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> bool:
        return True
