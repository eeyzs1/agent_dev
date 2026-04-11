from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

logger = logging.getLogger(__name__)


class MetricEventType(StrEnum):
    AGENT_TASK_STARTED = "agent_task_started"
    AGENT_TASK_COMPLETED = "agent_task_completed"
    AGENT_TASK_FAILED = "agent_task_failed"
    DOCUMENT_CREATED = "document_created"
    DOCUMENT_UPDATED = "document_updated"
    DOCUMENT_LOCKED = "document_locked"
    CODE_GENERATED = "code_generated"
    CODE_ACCEPTED = "code_accepted"
    CODE_REJECTED = "code_rejected"
    CODE_REVIEWED = "code_reviewed"
    CODE_MERGED = "code_merged"
    TEST_GENERATED = "test_generated"
    TEST_PASSED = "test_passed"
    TEST_FAILED = "test_failed"
    REVIEW_ISSUE_FOUND = "review_issue_found"
    REVIEW_ROUND_COMPLETED = "review_round_completed"
    HANDOFF_INITIATED = "handoff_initiated"
    HANDOFF_ACCEPTED = "handoff_accepted"
    HANDOFF_REJECTED = "handoff_rejected"
    CONFLICT_DETECTED = "conflict_detected"
    CONFLICT_RESOLVED = "conflict_resolved"
    WORKFLOW_STARTED = "workflow_started"
    WORKFLOW_COMPLETED = "workflow_completed"
    WORKFLOW_STEP_COMPLETED = "workflow_step_completed"
    USER_ACTION = "user_action"
    BUG_REPORTED = "bug_reported"
    COVERAGE_MEASURED = "coverage_measured"


@dataclass
class MetricEvent:
    event_type: MetricEventType
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))
    source: str = ""
    region: str = "default"
    tenant_id: str = ""
    user_id: str = ""
    agent_id: str = ""
    agent_type: str = ""
    workflow_id: str = ""
    task_id: str = ""
    document_id: str = ""
    document_type: str = ""
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_type": self.event_type.value,
            "timestamp": self.timestamp.isoformat(),
            "source": self.source,
            "region": self.region,
            "tenant_id": self.tenant_id,
            "user_id": self.user_id,
            "agent_id": self.agent_id,
            "agent_type": self.agent_type,
            "workflow_id": self.workflow_id,
            "task_id": self.task_id,
            "document_id": self.document_id,
            "document_type": self.document_type,
            "data": self.data,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> MetricEvent:
        et = d["event_type"]
        if isinstance(et, str):
            et = MetricEventType(et)
        ts = d.get("timestamp")
        if isinstance(ts, str):
            ts = datetime.fromisoformat(ts)
        elif ts is None:
            ts = datetime.now(UTC)
        return cls(
            event_type=et,
            timestamp=ts,
            source=d.get("source", ""),
            region=d.get("region", "default"),
            tenant_id=d.get("tenant_id", ""),
            user_id=d.get("user_id", ""),
            agent_id=d.get("agent_id", ""),
            agent_type=d.get("agent_type", ""),
            workflow_id=d.get("workflow_id", ""),
            task_id=d.get("task_id", ""),
            document_id=d.get("document_id", ""),
            document_type=d.get("document_type", ""),
            data=d.get("data", {}),
        )


class MetricsCollector:
    def __init__(self, max_events: int = 100000):
        self._events: list[MetricEvent] = []
        self._max_events = max_events
        self._lock = threading.Lock()
        self._subscribers: list[Any] = []

    def record(self, event: MetricEvent) -> None:
        with self._lock:
            self._events.append(event)
            if len(self._events) > self._max_events:
                excess = len(self._events) - self._max_events
                del self._events[:excess]
        for sub in self._subscribers:
            try:
                sub.on_metric_event(event)
            except Exception:
                logger.exception("Subscriber failed to handle metric event")

    def record_event(
        self,
        event_type: MetricEventType,
        *,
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
        data: dict[str, Any] | None = None,
    ) -> MetricEvent:
        event = MetricEvent(
            event_type=event_type,
            source=source,
            region=region,
            tenant_id=tenant_id,
            user_id=user_id,
            agent_id=agent_id,
            agent_type=agent_type,
            workflow_id=workflow_id,
            task_id=task_id,
            document_id=document_id,
            document_type=document_type,
            data=data or {},
        )
        self.record(event)
        return event

    def subscribe(self, subscriber: Any) -> None:
        self._subscribers.append(subscriber)

    def unsubscribe(self, subscriber: Any) -> None:
        self._subscribers = [s for s in self._subscribers if s is not subscriber]

    def get_events(
        self,
        event_type: MetricEventType | None = None,
        region: str | None = None,
        tenant_id: str | None = None,
        agent_type: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        limit: int | None = None,
    ) -> list[MetricEvent]:
        with self._lock:
            events = list(self._events)
        if event_type is not None:
            events = [e for e in events if e.event_type == event_type]
        if region is not None:
            events = [e for e in events if e.region == region]
        if tenant_id is not None:
            events = [e for e in events if e.tenant_id == tenant_id]
        if agent_type is not None:
            events = [e for e in events if e.agent_type == agent_type]
        if since is not None:
            events = [e for e in events if e.timestamp >= since]
        if until is not None:
            events = [e for e in events if e.timestamp <= until]
        if limit is not None:
            events = events[-limit:]
        return events

    def count_events(
        self,
        event_type: MetricEventType | None = None,
        region: str | None = None,
        tenant_id: str | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> int:
        return len(self.get_events(
            event_type=event_type,
            region=region,
            tenant_id=tenant_id,
            since=since,
            until=until,
        ))

    def get_unique_users(
        self,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> set[str]:
        events = self.get_events(since=since, until=until)
        return {e.user_id for e in events if e.user_id}

    def get_unique_agents(
        self,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> set[str]:
        events = self.get_events(since=since, until=until)
        return {e.agent_id for e in events if e.agent_id}

    def clear(self) -> None:
        with self._lock:
            self._events.clear()

    @property
    def event_count(self) -> int:
        with self._lock:
            return len(self._events)

    def get_event_type_counts(
        self,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> dict[str, int]:
        events = self.get_events(since=since, until=until)
        counts: dict[str, int] = {}
        for e in events:
            key = e.event_type.value
            counts[key] = counts.get(key, 0) + 1
        return counts


_default_collector: MetricsCollector | None = None


def get_default_collector() -> MetricsCollector:
    global _default_collector
    if _default_collector is None:
        _default_collector = MetricsCollector()
    return _default_collector
