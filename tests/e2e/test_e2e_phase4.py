from datetime import datetime, timedelta, timezone

from src.metrics.alerting import AlertManager, AlertSeverity, AlertStatus, HealthChecker
from src.metrics.collector import MetricEvent, MetricEventType, MetricsCollector
from src.metrics.engine import MetricPeriod, MetricsEngine


def _seed_full_system(collector: MetricsCollector) -> None:
    now = datetime.now(timezone.utc)
    collector.record(MetricEvent(
        event_type=MetricEventType.WORKFLOW_STEP_COMPLETED,
        workflow_id="wf-1",
        data={"step": "requirement_analysis"},
        timestamp=now - timedelta(hours=6),
    ))
    collector.record(MetricEvent(
        event_type=MetricEventType.CODE_GENERATED,
        workflow_id="wf-1",
        data={"lines": 300},
        timestamp=now - timedelta(hours=4),
    ))
    for _ in range(5):
        collector.record_event(MetricEventType.CODE_ACCEPTED, data={"lines": 50})
    for _ in range(5):
        collector.record_event(MetricEventType.CODE_REJECTED)
    for _ in range(6):
        collector.record_event(MetricEventType.TEST_GENERATED, data={"ai_generated": True})
    for _ in range(4):
        collector.record_event(MetricEventType.TEST_GENERATED, data={"ai_generated": False})
    for _ in range(3):
        collector.record_event(MetricEventType.REVIEW_ROUND_COMPLETED, data={"pr_id": "pr-1"})
    collector.record_event(MetricEventType.COVERAGE_MEASURED, data={"coverage": 0.75})
    collector.record_event(MetricEventType.COVERAGE_MEASURED, data={"coverage": 0.82})
    for _ in range(3):
        collector.record_event(MetricEventType.REVIEW_ISSUE_FOUND)
    collector.record_event(MetricEventType.CODE_REVIEWED, data={"human_found_issues": 2})
    collector.record_event(MetricEventType.CONFLICT_DETECTED)
    collector.record_event(MetricEventType.CONFLICT_RESOLVED)
    collector.record_event(
        MetricEventType.HANDOFF_INITIATED,
        data={"cross_region": True, "handoff_id": "h-1"},
        region="ap-east",
    )
    collector.record_event(
        MetricEventType.HANDOFF_ACCEPTED,
        data={"cross_region": True, "context_complete": True, "handoff_id": "h-1"},
        region="eu-west",
    )
    collector.record_event(MetricEventType.AGENT_TASK_STARTED, user_id="u1", agent_id="a1", region="ap-east")
    collector.record_event(MetricEventType.AGENT_TASK_STARTED, user_id="u2", agent_id="a2", region="ap-east")
    collector.record_event(MetricEventType.AGENT_TASK_STARTED, user_id="u3", agent_id="a3", region="eu-west")
    collector.record_event(MetricEventType.DOCUMENT_CREATED, data={"uds_compliant": True})
    collector.record_event(MetricEventType.DOCUMENT_CREATED, data={"uds_compliant": True})
    collector.record_event(MetricEventType.DOCUMENT_CREATED, data={"uds_compliant": False})
    collector.record_event(MetricEventType.WORKFLOW_STEP_COMPLETED, data={"automated": True})
    collector.record_event(MetricEventType.WORKFLOW_STEP_COMPLETED, data={"automated": False})
    collector.record_event(MetricEventType.BUG_REPORTED)


class TestE2EPhase4MetricsPipeline:
    def test_full_metrics_collection_and_computation(self):
        collector = MetricsCollector()
        _seed_full_system(collector)
        engine = MetricsEngine(collector)
        engine.set_totals(total_developers=10, total_documents=20)
        snapshot = engine.compute(MetricPeriod.DAY)
        d = snapshot.to_dict()
        assert d["efficiency"]["code_adoption_rate"] == 0.5
        assert d["efficiency"]["test_auto_gen_rate"] == 0.6
        assert d["quality"]["test_coverage"] > 0.7
        assert d["collaboration"]["agent_concurrent_capacity"] == 2
        assert d["adoption"]["agent_usage_rate"] == 0.3

    def test_alert_evaluation_on_metrics(self):
        collector = MetricsCollector()
        _seed_full_system(collector)
        engine = MetricsEngine(collector)
        manager = AlertManager(engine)
        alerts = manager.evaluate()
        assert len(alerts) >= 1
        alert_types = {a.rule_id for a in alerts}
        assert "low_code_adoption" in alert_types

    def test_health_check_integration(self):
        collector = MetricsCollector()
        _seed_full_system(collector)
        checker = HealthChecker(collector)
        results = checker.check_all()
        assert len(results) >= 3
        assert all(isinstance(r.to_dict(), dict) for r in results)

    def test_alert_lifecycle(self):
        collector = MetricsCollector()
        _seed_full_system(collector)
        engine = MetricsEngine(collector)
        manager = AlertManager(engine)
        alerts = manager.evaluate()
        assert len(alerts) >= 1
        for alert in alerts:
            assert alert.status == AlertStatus.ACTIVE
            assert manager.acknowledge_alert(alert.id) is True
            assert alert.status == AlertStatus.ACKNOWLEDGED
            assert manager.resolve_alert(alert.id) is True
            assert alert.status == AlertStatus.RESOLVED
        active = manager.get_active_alerts()
        assert len(active) == 0

    def test_metrics_trend_computation(self):
        collector = MetricsCollector()
        _seed_full_system(collector)
        engine = MetricsEngine(collector)
        trend = engine.compute_trend("efficiency.code_adoption_rate", periods=3)
        assert len(trend) == 3
        for point in trend:
            assert "timestamp" in point
            assert "value" in point

    def test_event_counts_integration(self):
        collector = MetricsCollector()
        _seed_full_system(collector)
        counts = collector.get_event_type_counts()
        assert counts.get("code_accepted", 0) == 5
        assert counts.get("code_rejected", 0) == 5
        assert counts.get("test_generated", 0) == 10

    def test_snapshot_persistence(self):
        collector = MetricsCollector()
        _seed_full_system(collector)
        engine = MetricsEngine(collector)
        engine.compute(MetricPeriod.DAY)
        engine.compute(MetricPeriod.WEEK)
        snapshots = engine.get_snapshots()
        assert len(snapshots) == 2
        latest = engine.get_latest_snapshot()
        assert latest is not None
        assert latest.period == MetricPeriod.WEEK

    def test_filtered_alerts(self):
        collector = MetricsCollector()
        _seed_full_system(collector)
        engine = MetricsEngine(collector)
        manager = AlertManager(engine)
        manager.evaluate()
        warnings = manager.get_alerts(severity=AlertSeverity.WARNING)
        criticals = manager.get_alerts(severity=AlertSeverity.CRITICAL)
        assert len(warnings) >= 1 or len(criticals) >= 1

    def test_alert_summary(self):
        collector = MetricsCollector()
        _seed_full_system(collector)
        engine = MetricsEngine(collector)
        manager = AlertManager(engine)
        manager.evaluate()
        counts = manager.get_alert_counts_by_severity()
        assert sum(counts.values()) >= 1
