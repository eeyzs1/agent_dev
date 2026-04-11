from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

logger = logging.getLogger(__name__)


class EventSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


@dataclass
class Event:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    event_type: str = ""
    source: str = ""
    source_region: str = ""
    timestamp: float = field(default_factory=time.time)
    payload: dict[str, Any] = field(default_factory=dict)
    severity: EventSeverity = EventSeverity.INFO
    correlation_id: str = ""
    causation_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "event_type": self.event_type,
            "source": self.source,
            "source_region": self.source_region,
            "timestamp": self.timestamp,
            "payload": self.payload,
            "severity": self.severity.value,
            "correlation_id": self.correlation_id,
            "causation_id": self.causation_id,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Event:
        data_copy = dict(data)
        if "severity" in data_copy and isinstance(data_copy["severity"], str):
            data_copy["severity"] = EventSeverity(data_copy["severity"])
        return cls(**data_copy)

    def to_json(self) -> str:
        return json.dumps(self.to_dict())


EventHandler = Callable[[Event], None]


class EventBus:
    def __init__(self, kafka_producer: Any = None, kafka_consumer_factory: Any = None) -> None:
        self._handlers: dict[str, list[EventHandler]] = {}
        self._kafka_producer = kafka_producer
        self._kafka_consumer_factory = kafka_consumer_factory
        self._event_log: list[Event] = []
        self._max_log_size = 10000

    def subscribe(self, event_type: str, handler: EventHandler) -> None:
        if event_type not in self._handlers:
            self._handlers[event_type] = []
        self._handlers[event_type].append(handler)

    def unsubscribe(self, event_type: str, handler: EventHandler) -> None:
        if event_type in self._handlers:
            self._handlers[event_type] = [
                h for h in self._handlers[event_type] if h != handler
            ]

    def publish(self, event: Event) -> None:
        self._log_event(event)

        if self._kafka_producer:
            self._publish_to_kafka(event)

        self._dispatch_locally(event)

    def _dispatch_locally(self, event: Event) -> None:
        handlers = self._handlers.get(event.event_type, [])
        for handler in handlers:
            try:
                handler(event)
            except Exception:
                logger.exception("Event handler failed for %s", event.event_type)

        wildcard_handlers = self._handlers.get("*", [])
        for handler in wildcard_handlers:
            try:
                handler(event)
            except Exception:
                logger.exception("Wildcard handler failed for %s", event.event_type)

    def _publish_to_kafka(self, event: Event) -> None:
        topic = self._get_topic_for_event(event)
        try:
            self._kafka_producer.send(
                topic,
                key=event.id.encode(),
                value=event.to_json().encode(),
            )
        except Exception:
            logger.exception("Failed to publish event to Kafka topic %s", topic)

    def _get_topic_for_event(self, event: Event) -> str:
        event_type_lower = event.event_type.lower()
        if "agent" in event_type_lower:
            return "agent-events"
        elif "handoff" in event_type_lower:
            return "handoff-events"
        elif "conflict" in event_type_lower:
            return "conflict-events"
        elif "notif" in event_type_lower:
            return "notification-events"
        elif "user" in event_type_lower:
            return "user-events"
        return "system-events"

    def _log_event(self, event: Event) -> None:
        self._event_log.append(event)
        if len(self._event_log) > self._max_log_size:
            self._event_log = self._event_log[-self._max_log_size // 2 :]

    def get_events(
        self,
        event_type: str | None = None,
        source: str | None = None,
        since: float | None = None,
        limit: int = 100,
    ) -> list[Event]:
        events = self._event_log
        if event_type:
            events = [e for e in events if e.event_type == event_type]
        if source:
            events = [e for e in events if e.source == source]
        if since:
            events = [e for e in events if e.timestamp >= since]
        return events[-limit:]

    def create_event(
        self,
        event_type: str,
        source: str,
        payload: dict[str, Any] | None = None,
        source_region: str = "",
        severity: EventSeverity = EventSeverity.INFO,
        correlation_id: str = "",
        causation_id: str = "",
    ) -> Event:
        return Event(
            event_type=event_type,
            source=source,
            source_region=source_region,
            payload=payload or {},
            severity=severity,
            correlation_id=correlation_id,
            causation_id=causation_id,
        )
