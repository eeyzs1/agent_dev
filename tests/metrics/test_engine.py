from datetime import datetime, timedelta, timezone

from src.metrics.collector import MetricEvent, MetricEventType, MetricsCollector
from src.metrics.engine import (
    AdoptionMetrics,
    CollaborationMetrics,
    EfficiencyMetrics,
    MetricCategory,
    MetricPeriod,
    MetricsEngine,
    MetricsSnapshot,
    QualityMetrics,
)


def _seed_efficiency_data(collector: MetricsCollector) -> None:
    now = datetime.now(timezone.utc)
    collector.record(MetricEvent(
        event_type=MetricEventType.WORKFLOW_STEP_COMPLETED,
        workflow_id="wf-1",
        data={"step": "requirement_analysis"},
        timestamp=now - timedelta(hours=5),
    ))
    collector.record(MetricEvent(
        event_type=MetricEventType.CODE_GENERATED,
        workflow_id="wf-1",
        data={"lines": 200},
        timestamp=now - timedelta(hours=3),
    ))
    for _ in range(7):
        collector.record_event(MetricEventType.CODE_ACCEPTED)
    for _ in range(3):
        collector.record_event(MetricEventType.CODE_REJECTED)
    for _ in range(8):
        collector.record_event(MetricEventType.TEST_GENERATED, data={"ai_generated": True})
    for _ in range(2):
        collector.record_event(MetricEventType.TEST_GENERATED, data={"ai_generated": False})
    for _ in range(6):
        collector.record_event(MetricEventType.REVIEW_ROUND_COMPLETED, data={"pr_id": "pr-1"})
    collector.record_event(MetricEventType.HANDOFF_INITIATED, data={"handoff_id": "h-1"})
    collector.record(MetricEvent(
        event_type=MetricEventType.HANDOFF_ACCEPTED,
        data={"handoff_id": "h-1"},
        timestamp=now - timedelta(hours=2),
    ))


def _seed_quality_data(collector: MetricsCollector) -> None:
    collector.record_event(MetricEventType.CODE_ACCEPTED, data={"lines": 500})
    collector.record_event(MetricEventType.BUG_REPORTED)
    collector.record_event(MetricEventType.COVERAGE_MEASURED, data={"coverage": 0.85})
    collector.record_event(MetricEventType.COVERAGE_MEASURED, data={"coverage": 0.90})
    for _ in range(5):
        collector.record_event(MetricEventType.REVIEW_ISSUE_FOUND)
    collector.record_event(MetricEventType.CODE_REVIEWED, data={"human_found_issues": 3})
    collector.record_event(MetricEventType.CONFLICT_DETECTED)
    collector.record_event(MetricEventType.CONFLICT_DETECTED)
    collector.record_event(MetricEventType.CONFLICT_RESOLVED)


def _seed_collaboration_data(collector: MetricsCollector) -> None:
    collector.record_event(
        MetricEventType.HANDOFF_INITIATED,
        data={"cross_region": True},
        region="ap-east",
    )
    collector.record_event(
        MetricEventType.HANDOFF_ACCEPTED,
        data={"cross_region": True, "context_complete": True},
        region="eu-west",
    )
    collector.record_event(
        MetricEventType.HANDOFF_ACCEPTED,
        data={"cross_region": False, "context_complete": True},
    )
    collector.record_event(MetricEventType.AGENT_TASK_STARTED, agent_id="a1", region="ap-east")
    collector.record_event(MetricEventType.AGENT_TASK_STARTED, agent_id="a2", region="ap-east")
    collector.record_event(MetricEventType.AGENT_TASK_STARTED, agent_id="a3", region="eu-west")


def _seed_adoption_data(collector: MetricsCollector) -> None:
    collector.record_event(MetricEventType.AGENT_TASK_STARTED, user_id="u1")
    collector.record_event(MetricEventType.AGENT_TASK_STARTED, user_id="u2")
    collector.record_event(MetricEventType.DOCUMENT_CREATED, data={"uds_compliant": True})
    collector.record_event(MetricEventType.DOCUMENT_CREATED, data={"uds_compliant": True})
    collector.record_event(MetricEventType.DOCUMENT_CREATED, data={"uds_compliant": False})
    collector.record_event(MetricEventType.WORKFLOW_STEP_COMPLETED, data={"automated": True})
    collector.record_event(MetricEventType.WORKFLOW_STEP_COMPLETED, data={"automated": True})
    collector.record_event(MetricEventType.WORKFLOW_STEP_COMPLETED, data={"automated": False})


class TestEfficiencyMetrics:
    def test_code_adoption_rate(self):
        collector = MetricsCollector()
        for _ in range(7):
            collector.record_event(MetricEventType.CODE_ACCEPTED)
        for _ in range(3):
            collector.record_event(MetricEventType.CODE_REJECTED)
        engine = MetricsEngine(collector)
        snapshot = engine.compute()
        assert abs(snapshot.efficiency.code_adoption_rate - 0.7) < 0.01

    def test_code_adoption_rate_no_data(self):
        collector = MetricsCollector()
        engine = MetricsEngine(collector)
        snapshot = engine.compute()
        assert snapshot.efficiency.code_adoption_rate == 0.0

    def test_test_auto_gen_rate(self):
        collector = MetricsCollector()
        for _ in range(8):
            collector.record_event(MetricEventType.TEST_GENERATED, data={"ai_generated": True})
        for _ in range(2):
            collector.record_event(MetricEventType.TEST_GENERATED, data={"ai_generated": False})
        engine = MetricsEngine(collector)
        snapshot = engine.compute()
        assert abs(snapshot.efficiency.test_auto_gen_rate - 0.8) < 0.01

    def test_human_review_rounds(self):
        collector = MetricsCollector()
        for _ in range(4):
            collector.record_event(MetricEventType.REVIEW_ROUND_COMPLETED, data={"pr_id": "pr-1"})
        for _ in range(2):
            collector.record_event(MetricEventType.REVIEW_ROUND_COMPLETED, data={"pr_id": "pr-2"})
        engine = MetricsEngine(collector)
        snapshot = engine.compute()
        assert snapshot.efficiency.human_review_rounds == 3.0

    def test_full_efficiency_computation(self):
        collector = MetricsCollector()
        _seed_efficiency_data(collector)
        engine = MetricsEngine(collector)
        snapshot = engine.compute()
        assert snapshot.efficiency.code_adoption_rate > 0
        assert snapshot.efficiency.test_auto_gen_rate > 0
        assert snapshot.efficiency.human_review_rounds > 0


class TestQualityMetrics:
    def test_ai_code_bug_rate(self):
        collector = MetricsCollector()
        collector.record_event(MetricEventType.CODE_ACCEPTED, data={"lines": 1000})
        collector.record_event(MetricEventType.BUG_REPORTED)
        collector.record_event(MetricEventType.BUG_REPORTED)
        engine = MetricsEngine(collector)
        snapshot = engine.compute()
        assert snapshot.quality.ai_code_bug_rate == 2.0

    def test_test_coverage(self):
        collector = MetricsCollector()
        collector.record_event(MetricEventType.COVERAGE_MEASURED, data={"coverage": 0.80})
        collector.record_event(MetricEventType.COVERAGE_MEASURED, data={"coverage": 0.90})
        engine = MetricsEngine(collector)
        snapshot = engine.compute()
        assert abs(snapshot.quality.test_coverage - 0.85) < 0.01

    def test_review_issue_detection_rate(self):
        collector = MetricsCollector()
        for _ in range(5):
            collector.record_event(MetricEventType.REVIEW_ISSUE_FOUND)
        collector.record_event(MetricEventType.CODE_REVIEWED, data={"human_found_issues": 5})
        engine = MetricsEngine(collector)
        snapshot = engine.compute()
        assert abs(snapshot.quality.review_issue_detection_rate - 0.5) < 0.01

    def test_conflict_resolution_rate(self):
        collector = MetricsCollector()
        for _ in range(4):
            collector.record_event(MetricEventType.CONFLICT_DETECTED)
        for _ in range(3):
            collector.record_event(MetricEventType.CONFLICT_RESOLVED)
        engine = MetricsEngine(collector)
        snapshot = engine.compute()
        assert abs(snapshot.quality.conflict_resolution_rate - 0.75) < 0.01

    def test_quality_no_data(self):
        collector = MetricsCollector()
        engine = MetricsEngine(collector)
        snapshot = engine.compute()
        assert snapshot.quality.test_coverage == 0.0
        assert snapshot.quality.conflict_resolution_rate == 0.0


class TestCollaborationMetrics:
    def test_cross_region_completion_rate(self):
        collector = MetricsCollector()
        _seed_collaboration_data(collector)
        engine = MetricsEngine(collector)
        snapshot = engine.compute()
        assert snapshot.collaboration.cross_region_task_completion_rate > 0

    def test_handoff_completeness_rate(self):
        collector = MetricsCollector()
        collector.record_event(
            MetricEventType.HANDOFF_ACCEPTED,
            data={"context_complete": True},
        )
        collector.record_event(
            MetricEventType.HANDOFF_ACCEPTED,
            data={"context_complete": False},
        )
        engine = MetricsEngine(collector)
        snapshot = engine.compute()
        assert abs(snapshot.collaboration.handoff_completeness_rate - 0.5) < 0.01

    def test_agent_concurrent_capacity(self):
        collector = MetricsCollector()
        collector.record_event(MetricEventType.AGENT_TASK_STARTED, agent_id="a1", region="ap-east")
        collector.record_event(MetricEventType.AGENT_TASK_STARTED, agent_id="a2", region="ap-east")
        collector.record_event(MetricEventType.AGENT_TASK_STARTED, agent_id="a3", region="eu-west")
        engine = MetricsEngine(collector)
        snapshot = engine.compute()
        assert snapshot.collaboration.agent_concurrent_capacity == 2


class TestAdoptionMetrics:
    def test_agent_usage_rate(self):
        collector = MetricsCollector()
        collector.record_event(MetricEventType.AGENT_TASK_STARTED, user_id="u1")
        collector.record_event(MetricEventType.AGENT_TASK_STARTED, user_id="u2")
        engine = MetricsEngine(collector)
        engine.set_totals(total_developers=10, total_documents=100)
        snapshot = engine.compute()
        assert abs(snapshot.adoption.agent_usage_rate - 0.2) < 0.01

    def test_uds_doc_coverage(self):
        collector = MetricsCollector()
        collector.record_event(MetricEventType.DOCUMENT_CREATED, data={"uds_compliant": True})
        collector.record_event(MetricEventType.DOCUMENT_CREATED, data={"uds_compliant": True})
        collector.record_event(MetricEventType.DOCUMENT_CREATED, data={"uds_compliant": False})
        engine = MetricsEngine(collector)
        snapshot = engine.compute()
        assert abs(snapshot.adoption.uds_doc_coverage - 2 / 3) < 0.01

    def test_workflow_automation_rate(self):
        collector = MetricsCollector()
        collector.record_event(MetricEventType.WORKFLOW_STEP_COMPLETED, data={"automated": True})
        collector.record_event(MetricEventType.WORKFLOW_STEP_COMPLETED, data={"automated": True})
        collector.record_event(MetricEventType.WORKFLOW_STEP_COMPLETED, data={"automated": False})
        engine = MetricsEngine(collector)
        snapshot = engine.compute()
        assert abs(snapshot.adoption.workflow_automation_rate - 2 / 3) < 0.01


class TestMetricsSnapshot:
    def test_snapshot_to_dict(self):
        snapshot = MetricsSnapshot(
            period=MetricPeriod.DAY,
            efficiency=EfficiencyMetrics(code_adoption_rate=0.65),
            quality=QualityMetrics(test_coverage=0.85),
            collaboration=CollaborationMetrics(agent_concurrent_capacity=10),
            adoption=AdoptionMetrics(agent_usage_rate=0.75),
        )
        d = snapshot.to_dict()
        assert d["period"] == "day"
        assert d["efficiency"]["code_adoption_rate"] == 0.65
        assert d["quality"]["test_coverage"] == 0.85
        assert d["collaboration"]["agent_concurrent_capacity"] == 10
        assert d["adoption"]["agent_usage_rate"] == 0.75

    def test_snapshot_rounding(self):
        metrics = EfficiencyMetrics(code_adoption_rate=0.654321)
        d = metrics.to_dict()
        assert d["code_adoption_rate"] == 0.6543


class TestMetricsEngine:
    def test_compute_returns_snapshot(self):
        collector = MetricsCollector()
        engine = MetricsEngine(collector)
        snapshot = engine.compute()
        assert isinstance(snapshot, MetricsSnapshot)
        assert snapshot.period == MetricPeriod.DAY

    def test_compute_different_periods(self):
        collector = MetricsCollector()
        engine = MetricsEngine(collector)
        for period in MetricPeriod:
            snapshot = engine.compute(period)
            assert snapshot.period == period

    def test_get_snapshots(self):
        collector = MetricsCollector()
        engine = MetricsEngine(collector)
        engine.compute()
        engine.compute()
        snapshots = engine.get_snapshots()
        assert len(snapshots) == 2

    def test_get_latest_snapshot(self):
        collector = MetricsCollector()
        engine = MetricsEngine(collector)
        assert engine.get_latest_snapshot() is None
        engine.compute()
        assert engine.get_latest_snapshot() is not None

    def test_compute_trend(self):
        collector = MetricsCollector()
        collector.record_event(MetricEventType.CODE_ACCEPTED, data={"lines": 100})
        engine = MetricsEngine(collector)
        trend = engine.compute_trend("efficiency.code_adoption_rate", periods=3)
        assert len(trend) == 3
        assert all("timestamp" in t and "value" in t for t in trend)

    def test_resolve_metric_path(self):
        collector = MetricsCollector()
        engine = MetricsEngine(collector)
        snapshot = engine.compute()
        val = engine._resolve_metric_path(snapshot, "efficiency.code_adoption_rate")
        assert isinstance(val, float)
        val2 = engine._resolve_metric_path(snapshot, "nonexistent.path")
        assert val2 is None

    def test_full_pipeline(self):
        collector = MetricsCollector()
        _seed_efficiency_data(collector)
        _seed_quality_data(collector)
        _seed_collaboration_data(collector)
        _seed_adoption_data(collector)
        engine = MetricsEngine(collector)
        engine.set_totals(total_developers=5, total_documents=10)
        snapshot = engine.compute()
        d = snapshot.to_dict()
        assert "efficiency" in d
        assert "quality" in d
        assert "collaboration" in d
        assert "adoption" in d
