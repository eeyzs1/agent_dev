from datetime import datetime, timedelta, timezone

from src.metrics.alerting import (
    Alert,
    AlertManager,
    AlertRule,
    AlertSeverity,
    AlertStatus,
    ComparisonOperator,
    DEFAULT_ALERT_RULES,
    HealthChecker,
    HealthStatus,
)
from src.metrics.collector import MetricEventType, MetricsCollector
from src.metrics.engine import MetricsEngine


def _create_engine_with_low_adoption() -> tuple[MetricsCollector, MetricsEngine]:
    collector = MetricsCollector()
    collector.record_event(MetricEventType.CODE_ACCEPTED)
    collector.record_event(MetricEventType.CODE_REJECTED)
    collector.record_event(MetricEventType.CODE_REJECTED)
    collector.record_event(MetricEventType.CODE_REJECTED)
    engine = MetricsEngine(collector)
    return collector, engine


def _create_engine_with_good_metrics() -> tuple[MetricsCollector, MetricsEngine]:
    collector = MetricsCollector()
    for _ in range(8):
        collector.record_event(MetricEventType.CODE_ACCEPTED)
    for _ in range(2):
        collector.record_event(MetricEventType.CODE_REJECTED)
    collector.record_event(MetricEventType.COVERAGE_MEASURED, data={"coverage": 0.90})
    for _ in range(3):
        collector.record_event(MetricEventType.CONFLICT_DETECTED)
    for _ in range(3):
        collector.record_event(MetricEventType.CONFLICT_RESOLVED)
    engine = MetricsEngine(collector)
    return collector, engine


class TestAlertRule:
    def test_gt_operator(self):
        rule = AlertRule(id="r1", name="test", metric_path="x", operator=ComparisonOperator.GT, threshold=5.0)
        assert rule.evaluate(6.0) is True
        assert rule.evaluate(5.0) is False
        assert rule.evaluate(4.0) is False

    def test_lt_operator(self):
        rule = AlertRule(id="r2", name="test", metric_path="x", operator=ComparisonOperator.LT, threshold=0.8)
        assert rule.evaluate(0.5) is True
        assert rule.evaluate(0.8) is False
        assert rule.evaluate(0.9) is False

    def test_gte_operator(self):
        rule = AlertRule(id="r3", name="test", metric_path="x", operator=ComparisonOperator.GTE, threshold=5.0)
        assert rule.evaluate(5.0) is True
        assert rule.evaluate(6.0) is True
        assert rule.evaluate(4.0) is False

    def test_eq_operator(self):
        rule = AlertRule(id="r4", name="test", metric_path="x", operator=ComparisonOperator.EQ, threshold=1.0)
        assert rule.evaluate(1.0) is True
        assert rule.evaluate(0.0) is False


class TestAlert:
    def test_alert_to_dict(self):
        alert = Alert(
            id="alert-000001",
            rule_id="low_code_adoption",
            rule_name="代码生成采纳率过低",
            severity=AlertSeverity.WARNING,
            message="AI 生成代码采纳率低于 60%",
            metric_path="efficiency.code_adoption_rate",
            metric_value=0.25,
            threshold=0.6,
        )
        d = alert.to_dict()
        assert d["id"] == "alert-000001"
        assert d["severity"] == "warning"
        assert d["status"] == "active"
        assert d["metric_value"] == 0.25

    def test_alert_default_status(self):
        alert = Alert(id="a1", rule_id="r1", rule_name="test", severity=AlertSeverity.INFO)
        assert alert.status == AlertStatus.ACTIVE


class TestAlertManager:
    def test_default_rules_loaded(self):
        _, engine = _create_engine_with_good_metrics()
        manager = AlertManager(engine)
        rules = manager.get_rules()
        assert len(rules) == len(DEFAULT_ALERT_RULES)

    def test_add_custom_rule(self):
        _, engine = _create_engine_with_good_metrics()
        manager = AlertManager(engine)
        custom = AlertRule(
            id="custom_rule",
            name="Custom Rule",
            metric_path="efficiency.human_review_rounds",
            operator=ComparisonOperator.GT,
            threshold=3.0,
        )
        manager.add_rule(custom)
        rules = manager.get_rules()
        assert any(r.id == "custom_rule" for r in rules)

    def test_remove_rule(self):
        _, engine = _create_engine_with_good_metrics()
        manager = AlertManager(engine)
        assert manager.remove_rule("low_code_adoption") is True
        assert manager.remove_rule("nonexistent") is False

    def test_enable_disable_rule(self):
        _, engine = _create_engine_with_good_metrics()
        manager = AlertManager(engine)
        assert manager.disable_rule("low_code_adoption") is True
        rules = manager.get_rules()
        assert not any(r.id == "low_code_adoption" and r.enabled for r in rules)
        assert manager.enable_rule("low_code_adoption") is True

    def test_evaluate_triggers_alert(self):
        _, engine = _create_engine_with_low_adoption()
        manager = AlertManager(engine, rules=[
            AlertRule(
                id="low_code_adoption",
                name="代码生成采纳率过低",
                metric_path="efficiency.code_adoption_rate",
                operator=ComparisonOperator.LT,
                threshold=0.6,
                severity=AlertSeverity.WARNING,
                cooldown_seconds=0,
            ),
        ])
        alerts = manager.evaluate()
        assert len(alerts) >= 1
        assert any(a.rule_id == "low_code_adoption" for a in alerts)

    def test_evaluate_no_alert_when_healthy(self):
        _, engine = _create_engine_with_good_metrics()
        manager = AlertManager(engine, rules=[
            AlertRule(
                id="low_code_adoption",
                name="代码生成采纳率过低",
                metric_path="efficiency.code_adoption_rate",
                operator=ComparisonOperator.LT,
                threshold=0.6,
                severity=AlertSeverity.WARNING,
                cooldown_seconds=0,
            ),
        ])
        alerts = manager.evaluate()
        low_adoption = [a for a in alerts if a.rule_id == "low_code_adoption"]
        assert len(low_adoption) == 0

    def test_disabled_rule_not_evaluated(self):
        _, engine = _create_engine_with_low_adoption()
        rule = AlertRule(
            id="low_code_adoption",
            name="代码生成采纳率过低",
            metric_path="efficiency.code_adoption_rate",
            operator=ComparisonOperator.LT,
            threshold=0.6,
            severity=AlertSeverity.WARNING,
            enabled=False,
        )
        manager = AlertManager(engine, rules=[rule])
        alerts = manager.evaluate()
        assert len(alerts) == 0

    def test_acknowledge_alert(self):
        _, engine = _create_engine_with_low_adoption()
        manager = AlertManager(engine, rules=[
            AlertRule(
                id="low_code_adoption",
                name="代码生成采纳率过低",
                metric_path="efficiency.code_adoption_rate",
                operator=ComparisonOperator.LT,
                threshold=0.6,
                cooldown_seconds=0,
            ),
        ])
        alerts = manager.evaluate()
        assert len(alerts) >= 1
        alert = alerts[0]
        assert manager.acknowledge_alert(alert.id) is True
        assert alert.status == AlertStatus.ACKNOWLEDGED

    def test_resolve_alert(self):
        _, engine = _create_engine_with_low_adoption()
        manager = AlertManager(engine, rules=[
            AlertRule(
                id="low_code_adoption",
                name="代码生成采纳率过低",
                metric_path="efficiency.code_adoption_rate",
                operator=ComparisonOperator.LT,
                threshold=0.6,
                cooldown_seconds=0,
            ),
        ])
        alerts = manager.evaluate()
        alert = alerts[0]
        assert manager.resolve_alert(alert.id) is True
        assert alert.status == AlertStatus.RESOLVED

    def test_acknowledge_nonexistent_alert(self):
        _, engine = _create_engine_with_good_metrics()
        manager = AlertManager(engine)
        assert manager.acknowledge_alert("nonexistent") is False

    def test_get_active_alerts(self):
        _, engine = _create_engine_with_low_adoption()
        manager = AlertManager(engine, rules=[
            AlertRule(
                id="low_code_adoption",
                name="代码生成采纳率过低",
                metric_path="efficiency.code_adoption_rate",
                operator=ComparisonOperator.LT,
                threshold=0.6,
                cooldown_seconds=0,
            ),
        ])
        manager.evaluate()
        active = manager.get_active_alerts()
        assert len(active) >= 1

    def test_get_alerts_by_severity(self):
        _, engine = _create_engine_with_low_adoption()
        manager = AlertManager(engine, rules=[
            AlertRule(
                id="low_code_adoption",
                name="代码生成采纳率过低",
                metric_path="efficiency.code_adoption_rate",
                operator=ComparisonOperator.LT,
                threshold=0.6,
                severity=AlertSeverity.WARNING,
                cooldown_seconds=0,
            ),
        ])
        manager.evaluate()
        warnings = manager.get_alerts(severity=AlertSeverity.WARNING)
        assert len(warnings) >= 1

    def test_get_alert_counts_by_severity(self):
        _, engine = _create_engine_with_low_adoption()
        manager = AlertManager(engine, rules=[
            AlertRule(
                id="low_code_adoption",
                name="代码生成采纳率过低",
                metric_path="efficiency.code_adoption_rate",
                operator=ComparisonOperator.LT,
                threshold=0.6,
                severity=AlertSeverity.WARNING,
                cooldown_seconds=0,
            ),
        ])
        manager.evaluate()
        counts = manager.get_alert_counts_by_severity()
        assert counts.get("warning", 0) >= 1

    def test_alert_handler_called(self):
        _, engine = _create_engine_with_low_adoption()
        manager = AlertManager(engine, rules=[
            AlertRule(
                id="low_code_adoption",
                name="代码生成采纳率过低",
                metric_path="efficiency.code_adoption_rate",
                operator=ComparisonOperator.LT,
                threshold=0.6,
                cooldown_seconds=0,
            ),
        ])
        received = []
        manager.on_alert(lambda alert: received.append(alert))
        manager.evaluate()
        assert len(received) >= 1

    def test_cooldown_prevents_duplicate(self):
        _, engine = _create_engine_with_low_adoption()
        manager = AlertManager(engine, rules=[
            AlertRule(
                id="low_code_adoption",
                name="代码生成采纳率过低",
                metric_path="efficiency.code_adoption_rate",
                operator=ComparisonOperator.LT,
                threshold=0.6,
                cooldown_seconds=3600,
            ),
        ])
        first = manager.evaluate()
        assert len(first) >= 1
        second = manager.evaluate()
        assert len(second) == 0


class TestHealthChecker:
    def test_check_all(self):
        collector = MetricsCollector()
        checker = HealthChecker(collector)
        results = checker.check_all()
        assert len(results) >= 3
        assert all(isinstance(r, HealthStatus) for r in results)

    def test_check_component(self):
        collector = MetricsCollector()
        checker = HealthChecker(collector)
        status = checker.check_component("event_bus")
        assert status is not None
        assert status.healthy is True

    def test_check_nonexistent_component(self):
        collector = MetricsCollector()
        checker = HealthChecker(collector)
        assert checker.check_component("nonexistent") is None

    def test_register_custom_checker(self):
        collector = MetricsCollector()
        checker = HealthChecker(collector)
        checker.register_checker("custom", lambda: HealthStatus(component="custom", healthy=True, message="OK"))
        status = checker.check_component("custom")
        assert status is not None
        assert status.healthy is True

    def test_agent_pool_health(self):
        collector = MetricsCollector()
        for _ in range(15):
            collector.record_event(MetricEventType.AGENT_TASK_FAILED)
        checker = HealthChecker(collector)
        status = checker.check_component("agent_pool")
        assert status.healthy is False

    def test_health_status_to_dict(self):
        hs = HealthStatus(component="test", healthy=True, message="OK", details={"key": "val"})
        d = hs.to_dict()
        assert d["component"] == "test"
        assert d["healthy"] is True
        assert d["details"]["key"] == "val"
