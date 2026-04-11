from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from src.metrics.collector import MetricEventType, MetricsCollector
from src.metrics.engine import MetricCategory, MetricsEngine, MetricsSnapshot, resolve_metric_path

logger = logging.getLogger(__name__)


class AlertSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class AlertStatus(StrEnum):
    ACTIVE = "active"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"


class ComparisonOperator(StrEnum):
    GT = "gt"
    GTE = "gte"
    LT = "lt"
    LTE = "lte"
    EQ = "eq"
    NEQ = "neq"


@dataclass
class AlertRule:
    id: str
    name: str
    metric_path: str
    operator: ComparisonOperator
    threshold: float
    severity: AlertSeverity = AlertSeverity.WARNING
    category: MetricCategory = MetricCategory.EFFICIENCY
    description: str = ""
    cooldown_seconds: int = 300
    enabled: bool = True

    def evaluate(self, value: float) -> bool:
        ops = {
            ComparisonOperator.GT: lambda v, t: v > t,
            ComparisonOperator.GTE: lambda v, t: v >= t,
            ComparisonOperator.LT: lambda v, t: v < t,
            ComparisonOperator.LTE: lambda v, t: v <= t,
            ComparisonOperator.EQ: lambda v, t: v == t,
            ComparisonOperator.NEQ: lambda v, t: v != t,
        }
        return ops[self.operator](value, self.threshold)


@dataclass
class Alert:
    id: str
    rule_id: str
    rule_name: str
    severity: AlertSeverity
    status: AlertStatus = AlertStatus.ACTIVE
    message: str = ""
    metric_path: str = ""
    metric_value: float = 0.0
    threshold: float = 0.0
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))
    acknowledged_at: datetime | None = None
    resolved_at: datetime | None = None
    region: str = "default"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "rule_id": self.rule_id,
            "rule_name": self.rule_name,
            "severity": self.severity.value,
            "status": self.status.value,
            "message": self.message,
            "metric_path": self.metric_path,
            "metric_value": self.metric_value,
            "threshold": self.threshold,
            "timestamp": self.timestamp.isoformat(),
            "acknowledged_at": self.acknowledged_at.isoformat() if self.acknowledged_at else None,
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
            "region": self.region,
        }


@dataclass
class HealthStatus:
    component: str
    healthy: bool
    message: str = ""
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "component": self.component,
            "healthy": self.healthy,
            "message": self.message,
            "timestamp": self.timestamp.isoformat(),
            "details": self.details,
        }


DEFAULT_ALERT_RULES: list[AlertRule] = [
    AlertRule(
        id="low_code_adoption",
        name="代码生成采纳率过低",
        metric_path="efficiency.code_adoption_rate",
        operator=ComparisonOperator.LT,
        threshold=0.6,
        severity=AlertSeverity.WARNING,
        category=MetricCategory.EFFICIENCY,
        description="AI 生成代码采纳率低于 60%",
    ),
    AlertRule(
        id="low_test_coverage",
        name="测试覆盖率不足",
        metric_path="quality.test_coverage",
        operator=ComparisonOperator.LT,
        threshold=0.8,
        severity=AlertSeverity.WARNING,
        category=MetricCategory.QUALITY,
        description="测试覆盖率低于 80%",
    ),
    AlertRule(
        id="high_bug_rate",
        name="AI 代码 Bug 率过高",
        metric_path="quality.ai_code_bug_rate",
        operator=ComparisonOperator.GT,
        threshold=5.0,
        severity=AlertSeverity.CRITICAL,
        category=MetricCategory.QUALITY,
        description="AI 生成代码 Bug 率超过 5/千行",
    ),
    AlertRule(
        id="low_conflict_resolution",
        name="冲突解决成功率低",
        metric_path="quality.conflict_resolution_rate",
        operator=ComparisonOperator.LT,
        threshold=0.8,
        severity=AlertSeverity.WARNING,
        category=MetricCategory.QUALITY,
        description="冲突自动解决成功率低于 80%",
    ),
    AlertRule(
        id="low_agent_usage",
        name="Agent 使用率低",
        metric_path="adoption.agent_usage_rate",
        operator=ComparisonOperator.LT,
        threshold=0.6,
        severity=AlertSeverity.WARNING,
        category=MetricCategory.ADOPTION,
        description="Agent 使用率低于 60%",
    ),
    AlertRule(
        id="low_handoff_completeness",
        name="交接完整率低",
        metric_path="collaboration.handoff_completeness_rate",
        operator=ComparisonOperator.LT,
        threshold=0.9,
        severity=AlertSeverity.CRITICAL,
        category=MetricCategory.COLLABORATION,
        description="上下文交接完整率低于 90%",
    ),
    AlertRule(
        id="slow_handoff_wait",
        name="异步交接等待时间过长",
        metric_path="efficiency.async_handoff_wait_hours",
        operator=ComparisonOperator.GT,
        threshold=4.0,
        severity=AlertSeverity.WARNING,
        category=MetricCategory.EFFICIENCY,
        description="异步交接平均等待时间超过 4 小时",
    ),
    AlertRule(
        id="low_uds_coverage",
        name="UDS 文档覆盖率低",
        metric_path="adoption.uds_doc_coverage",
        operator=ComparisonOperator.LT,
        threshold=0.9,
        severity=AlertSeverity.WARNING,
        category=MetricCategory.ADOPTION,
        description="UDS 文档覆盖率低于 90%",
    ),
]


class AlertManager:
    def __init__(
        self,
        engine: MetricsEngine,
        rules: list[AlertRule] | None = None,
    ):
        self._engine = engine
        self._rules: dict[str, AlertRule] = {}
        self._alerts: list[Alert] = []
        self._last_fired: dict[str, datetime] = {}
        self._lock = threading.Lock()
        self._alert_handlers: list[Callable[[Alert], None]] = []
        self._alert_counter = 0

        for rule in (rules or DEFAULT_ALERT_RULES):
            self._rules[rule.id] = rule

    def add_rule(self, rule: AlertRule) -> None:
        self._rules[rule.id] = rule

    def remove_rule(self, rule_id: str) -> bool:
        if rule_id in self._rules:
            del self._rules[rule_id]
            return True
        return False

    def get_rules(self) -> list[AlertRule]:
        return list(self._rules.values())

    def enable_rule(self, rule_id: str) -> bool:
        if rule_id in self._rules:
            self._rules[rule_id].enabled = True
            return True
        return False

    def disable_rule(self, rule_id: str) -> bool:
        if rule_id in self._rules:
            self._rules[rule_id].enabled = False
            return True
        return False

    def on_alert(self, handler: Callable[[Alert], None]) -> None:
        self._alert_handlers.append(handler)

    def evaluate(self, snapshot: MetricsSnapshot | None = None) -> list[Alert]:
        if snapshot is None:
            snapshot = self._engine.compute()
        new_alerts: list[Alert] = []
        for rule in self._rules.values():
            if not rule.enabled:
                continue
            value = self._resolve_metric(snapshot, rule.metric_path)
            if value is None:
                continue
            if rule.evaluate(value):
                if self._in_cooldown(rule.id):
                    continue
                alert = self._create_alert(rule, value)
                new_alerts.append(alert)
                self._fire_alert(alert)
        return new_alerts

    def _resolve_metric(self, snapshot: MetricsSnapshot, path: str) -> float | None:
        obj = resolve_metric_path(snapshot, path)
        if isinstance(obj, (int, float)):
            return float(obj)
        return None

    def _in_cooldown(self, rule_id: str) -> bool:
        last = self._last_fired.get(rule_id)
        if last is None:
            return False
        rule = self._rules.get(rule_id)
        cooldown = rule.cooldown_seconds if rule else 300
        elapsed = (datetime.now(UTC) - last).total_seconds()
        return elapsed < cooldown

    def _create_alert(self, rule: AlertRule, value: float) -> Alert:
        with self._lock:
            self._alert_counter += 1
            alert_id = f"alert-{self._alert_counter:06d}"
        self._last_fired[rule.id] = datetime.now(UTC)
        alert = Alert(
            id=alert_id,
            rule_id=rule.id,
            rule_name=rule.name,
            severity=rule.severity,
            message=rule.description,
            metric_path=rule.metric_path,
            metric_value=value,
            threshold=rule.threshold,
        )
        with self._lock:
            self._alerts.append(alert)
        return alert

    def _fire_alert(self, alert: Alert) -> None:
        for handler in self._alert_handlers:
            try:
                handler(alert)
            except Exception:
                logger.exception("Alert handler failed for alert %s", alert.id)

    def acknowledge_alert(self, alert_id: str) -> bool:
        with self._lock:
            for alert in self._alerts:
                if alert.id == alert_id and alert.status == AlertStatus.ACTIVE:
                    alert.status = AlertStatus.ACKNOWLEDGED
                    alert.acknowledged_at = datetime.now(UTC)
                    return True
        return False

    def resolve_alert(self, alert_id: str) -> bool:
        with self._lock:
            for alert in self._alerts:
                if alert.id == alert_id and alert.status in (
                    AlertStatus.ACTIVE, AlertStatus.ACKNOWLEDGED,
                ):
                    alert.status = AlertStatus.RESOLVED
                    alert.resolved_at = datetime.now(UTC)
                    return True
        return False

    def get_alerts(
        self,
        status: AlertStatus | None = None,
        severity: AlertSeverity | None = None,
        limit: int = 100,
    ) -> list[Alert]:
        with self._lock:
            alerts = list(self._alerts)
        if status is not None:
            alerts = [a for a in alerts if a.status == status]
        if severity is not None:
            alerts = [a for a in alerts if a.severity == severity]
        return alerts[-limit:]

    def get_active_alerts(self) -> list[Alert]:
        return self.get_alerts(status=AlertStatus.ACTIVE)

    def get_alert_counts_by_severity(self) -> dict[str, int]:
        with self._lock:
            alerts = list(self._alerts)
        counts: dict[str, int] = {}
        for a in alerts:
            if a.status == AlertStatus.ACTIVE:
                key = a.severity.value
                counts[key] = counts.get(key, 0) + 1
        return counts


class HealthChecker:
    def __init__(self, collector: MetricsCollector):
        self._collector = collector
        self._checkers: dict[str, Callable[[], HealthStatus]] = {}
        self._register_default_checkers()

    def _register_default_checkers(self) -> None:
        self._checkers["event_bus"] = self._check_event_bus
        self._checkers["agent_pool"] = self._check_agent_pool
        self._checkers["metrics_collector"] = self._check_metrics_collector

    def register_checker(self, name: str, checker: Callable[[], HealthStatus]) -> None:
        self._checkers[name] = checker

    def check_all(self) -> list[HealthStatus]:
        results = []
        for name, checker in self._checkers.items():
            try:
                status = checker()
            except Exception as e:
                status = HealthStatus(
                    component=name,
                    healthy=False,
                    message=str(e),
                )
            results.append(status)
        return results

    def check_component(self, name: str) -> HealthStatus | None:
        checker = self._checkers.get(name)
        if checker is None:
            return None
        try:
            return checker()
        except Exception as e:
            return HealthStatus(component=name, healthy=False, message=str(e))

    def _check_event_bus(self) -> HealthStatus:
        event_count = self._collector.event_count
        return HealthStatus(
            component="event_bus",
            healthy=event_count >= 0,
            message=f"Event count: {event_count}",
            details={"event_count": event_count},
        )

    def _check_agent_pool(self) -> HealthStatus:
        active = self._collector.count_events(
            MetricEventType.AGENT_TASK_STARTED,
        ) - self._collector.count_events(
            MetricEventType.AGENT_TASK_COMPLETED,
        )
        failed = self._collector.count_events(
            MetricEventType.AGENT_TASK_FAILED,
        )
        healthy = True
        message = f"Active: {max(active, 0)}, Failed: {failed}"
        if failed > 10:
            healthy = False
            message = f"High failure count: {failed}"
        return HealthStatus(
            component="agent_pool",
            healthy=healthy,
            message=message,
            details={"active_tasks": max(active, 0), "failed_tasks": failed},
        )

    def _check_metrics_collector(self) -> HealthStatus:
        count = self._collector.event_count
        return HealthStatus(
            component="metrics_collector",
            healthy=True,
            message=f"Collected {count} events",
            details={"event_count": count},
        )
