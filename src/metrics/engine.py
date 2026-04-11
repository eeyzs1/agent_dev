from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

from src.metrics.collector import MetricEventType, MetricsCollector


def resolve_metric_path(obj: Any, path: str) -> Any:
    parts = path.split(".")
    current = obj
    for part in parts:
        if hasattr(current, part):
            current = getattr(current, part)
        elif isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return None
    return current


class MetricCategory(StrEnum):
    EFFICIENCY = "efficiency"
    QUALITY = "quality"
    COLLABORATION = "collaboration"
    ADOPTION = "adoption"


class MetricPeriod(StrEnum):
    HOUR = "hour"
    DAY = "day"
    WEEK = "week"
    MONTH = "month"
    QUARTER = "quarter"


@dataclass
class EfficiencyMetrics:
    requirement_to_code_hours: float = 0.0
    code_adoption_rate: float = 0.0
    test_auto_gen_rate: float = 0.0
    human_review_rounds: float = 0.0
    async_handoff_wait_hours: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "requirement_to_code_hours": round(self.requirement_to_code_hours, 2),
            "code_adoption_rate": round(self.code_adoption_rate, 4),
            "test_auto_gen_rate": round(self.test_auto_gen_rate, 4),
            "human_review_rounds": round(self.human_review_rounds, 2),
            "async_handoff_wait_hours": round(self.async_handoff_wait_hours, 2),
        }


@dataclass
class QualityMetrics:
    ai_code_bug_rate: float = 0.0
    test_coverage: float = 0.0
    review_issue_detection_rate: float = 0.0
    conflict_resolution_rate: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ai_code_bug_rate": round(self.ai_code_bug_rate, 4),
            "test_coverage": round(self.test_coverage, 4),
            "review_issue_detection_rate": round(self.review_issue_detection_rate, 4),
            "conflict_resolution_rate": round(self.conflict_resolution_rate, 4),
        }


@dataclass
class CollaborationMetrics:
    cross_region_task_completion_rate: float = 0.0
    handoff_completeness_rate: float = 0.0
    agent_concurrent_capacity: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "cross_region_task_completion_rate": round(self.cross_region_task_completion_rate, 4),
            "handoff_completeness_rate": round(self.handoff_completeness_rate, 4),
            "agent_concurrent_capacity": self.agent_concurrent_capacity,
        }


@dataclass
class AdoptionMetrics:
    agent_usage_rate: float = 0.0
    uds_doc_coverage: float = 0.0
    workflow_automation_rate: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent_usage_rate": round(self.agent_usage_rate, 4),
            "uds_doc_coverage": round(self.uds_doc_coverage, 4),
            "workflow_automation_rate": round(self.workflow_automation_rate, 4),
        }


@dataclass
class MetricsSnapshot:
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))
    period: MetricPeriod = MetricPeriod.DAY
    efficiency: EfficiencyMetrics = field(default_factory=EfficiencyMetrics)
    quality: QualityMetrics = field(default_factory=QualityMetrics)
    collaboration: CollaborationMetrics = field(default_factory=CollaborationMetrics)
    adoption: AdoptionMetrics = field(default_factory=AdoptionMetrics)

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "period": self.period.value,
            "efficiency": self.efficiency.to_dict(),
            "quality": self.quality.to_dict(),
            "collaboration": self.collaboration.to_dict(),
            "adoption": self.adoption.to_dict(),
        }


class MetricsEngine:
    def __init__(self, collector: MetricsCollector):
        self._collector = collector
        self._snapshots: list[MetricsSnapshot] = []
        self._total_developers: int = 0
        self._total_documents: int = 0

    def set_totals(self, total_developers: int, total_documents: int) -> None:
        self._total_developers = total_developers
        self._total_documents = total_documents

    def compute(self, period: MetricPeriod = MetricPeriod.DAY) -> MetricsSnapshot:
        now = datetime.now(UTC)
        since = self._period_start(now, period)
        efficiency = self._compute_efficiency(since, now)
        quality = self._compute_quality(since, now)
        collaboration = self._compute_collaboration(since, now)
        adoption = self._compute_adoption(since, now)
        snapshot = MetricsSnapshot(
            timestamp=now,
            period=period,
            efficiency=efficiency,
            quality=quality,
            collaboration=collaboration,
            adoption=adoption,
        )
        self._snapshots.append(snapshot)
        return snapshot

    def _period_start(self, now: datetime, period: MetricPeriod) -> datetime:
        deltas = {
            MetricPeriod.HOUR: timedelta(hours=1),
            MetricPeriod.DAY: timedelta(days=1),
            MetricPeriod.WEEK: timedelta(weeks=1),
            MetricPeriod.MONTH: timedelta(days=30),
            MetricPeriod.QUARTER: timedelta(days=90),
        }
        return now - deltas.get(period, timedelta(days=1))

    def _compute_efficiency(self, since: datetime, until: datetime) -> EfficiencyMetrics:
        req_approved = self._collector.get_events(
            event_type=MetricEventType.WORKFLOW_STEP_COMPLETED,
            since=since, until=until,
        )
        req_events = [e for e in req_approved if e.data.get("step") == "requirement_analysis"]
        code_events = self._collector.get_events(
            event_type=MetricEventType.CODE_GENERATED,
            since=since, until=until,
        )
        req_to_code_hours = self._compute_req_to_code_hours(req_events, code_events)

        code_accepted = self._collector.count_events(
            MetricEventType.CODE_ACCEPTED, since=since, until=until,
        )
        code_rejected = self._collector.count_events(
            MetricEventType.CODE_REJECTED, since=since, until=until,
        )
        total_code = code_accepted + code_rejected
        code_adoption = code_accepted / total_code if total_code > 0 else 0.0

        all_test_events = self._collector.get_events(
            event_type=MetricEventType.TEST_GENERATED, since=since, until=until,
        )
        ai_test_count = sum(1 for e in all_test_events if e.data.get("ai_generated", True))
        manual_test_count = sum(1 for e in all_test_events if not e.data.get("ai_generated", True))
        total_tests = ai_test_count + manual_test_count
        test_auto_gen = ai_test_count / total_tests if total_tests > 0 else 0.0

        review_rounds = self._collector.count_events(
            MetricEventType.REVIEW_ROUND_COMPLETED, since=since, until=until,
        )
        reviewed_prs = len({
            e.data.get("pr_id", e.task_id)
            for e in self._collector.get_events(
                MetricEventType.REVIEW_ROUND_COMPLETED, since=since, until=until,
            )
        })
        avg_rounds = review_rounds / reviewed_prs if reviewed_prs > 0 else 0.0

        handoff_init = self._collector.get_events(
            MetricEventType.HANDOFF_INITIATED, since=since, until=until,
        )
        handoff_accept = self._collector.get_events(
            MetricEventType.HANDOFF_ACCEPTED, since=since, until=until,
        )
        avg_wait = self._compute_avg_handoff_wait(handoff_init, handoff_accept)

        return EfficiencyMetrics(
            requirement_to_code_hours=req_to_code_hours,
            code_adoption_rate=code_adoption,
            test_auto_gen_rate=test_auto_gen,
            human_review_rounds=avg_rounds,
            async_handoff_wait_hours=avg_wait,
        )

    def _compute_req_to_code_hours(
        self, req_events: list, code_events: list,
    ) -> float:
        if not req_events or not code_events:
            return 0.0
        durations = []
        for ce in code_events:
            workflow_id = ce.workflow_id
            matching_req = [
                r for r in req_events
                if r.workflow_id == workflow_id and r.timestamp < ce.timestamp
            ]
            if matching_req:
                latest_req = max(matching_req, key=lambda r: r.timestamp)
                delta = (ce.timestamp - latest_req.timestamp).total_seconds() / 3600
                if delta >= 0:
                    durations.append(delta)
        return sum(durations) / len(durations) if durations else 0.0

    def _compute_avg_handoff_wait(self, init_events: list, accept_events: list) -> float:
        if not init_events or not accept_events:
            return 0.0
        accept_by_task = {}
        for ae in accept_events:
            task_id = ae.data.get("handoff_id", ae.task_id)
            accept_by_task[task_id] = ae
        durations = []
        for ie in init_events:
            task_id = ie.data.get("handoff_id", ie.task_id)
            ae = accept_by_task.get(task_id)
            if ae and ae.timestamp >= ie.timestamp:
                delta = (ae.timestamp - ie.timestamp).total_seconds() / 3600
                durations.append(delta)
        return sum(durations) / len(durations) if durations else 0.0

    def _compute_quality(self, since: datetime, until: datetime) -> QualityMetrics:
        bugs_in_ai = self._collector.count_events(
            MetricEventType.BUG_REPORTED, since=since, until=until,
        )
        ai_code_lines = sum(
            e.data.get("lines", 0)
            for e in self._collector.get_events(
                MetricEventType.CODE_ACCEPTED, since=since, until=until,
            )
        )
        bug_rate = bugs_in_ai / ai_code_lines * 1000 if ai_code_lines > 0 else 0.0

        coverage_events = self._collector.get_events(
            MetricEventType.COVERAGE_MEASURED, since=since, until=until,
        )
        if coverage_events:
            avg_cov = (
                sum(e.data.get("coverage", 0.0) for e in coverage_events)
                / len(coverage_events)
            )
        else:
            avg_cov = 0.0

        issues_found = self._collector.count_events(
            MetricEventType.REVIEW_ISSUE_FOUND, since=since, until=until,
        )
        total_issues = issues_found + sum(
            e.data.get("human_found_issues", 0)
            for e in self._collector.get_events(
                MetricEventType.CODE_REVIEWED, since=since, until=until,
            )
        )
        detection_rate = issues_found / total_issues if total_issues > 0 else 0.0

        conflicts = self._collector.count_events(
            MetricEventType.CONFLICT_DETECTED, since=since, until=until,
        )
        resolved = self._collector.count_events(
            MetricEventType.CONFLICT_RESOLVED, since=since, until=until,
        )
        resolution_rate = resolved / conflicts if conflicts > 0 else 0.0

        return QualityMetrics(
            ai_code_bug_rate=bug_rate,
            test_coverage=avg_cov,
            review_issue_detection_rate=detection_rate,
            conflict_resolution_rate=resolution_rate,
        )

    def _compute_collaboration(self, since: datetime, until: datetime) -> CollaborationMetrics:
        cross_region_tasks = [
            e for e in self._collector.get_events(
                MetricEventType.HANDOFF_INITIATED, since=since, until=until,
            )
            if e.data.get("cross_region", False)
        ]
        completed_cross = [
            e for e in self._collector.get_events(
                MetricEventType.HANDOFF_ACCEPTED, since=since, until=until,
            )
            if e.data.get("cross_region", False)
        ]
        total_cross = len(cross_region_tasks)
        completion_rate = len(completed_cross) / total_cross if total_cross > 0 else 0.0

        handoffs = self._collector.get_events(
            MetricEventType.HANDOFF_ACCEPTED, since=since, until=until,
        )
        complete_handoffs = sum(
            1 for h in handoffs if h.data.get("context_complete", True)
        )
        total_handoffs = len(handoffs)
        completeness = complete_handoffs / total_handoffs if total_handoffs > 0 else 0.0

        agent_started = self._collector.get_events(
            MetricEventType.AGENT_TASK_STARTED, since=since, until=until,
        )
        active_per_region: dict[str, set[str]] = {}
        for e in agent_started:
            active_per_region.setdefault(e.region, set()).add(e.agent_id)
        max_concurrent = max(
            (len(agents) for agents in active_per_region.values()),
            default=0,
        )

        return CollaborationMetrics(
            cross_region_task_completion_rate=completion_rate,
            handoff_completeness_rate=completeness,
            agent_concurrent_capacity=max_concurrent,
        )

    def _compute_adoption(self, since: datetime, until: datetime) -> AdoptionMetrics:
        users_with_agent = set()
        for e in self._collector.get_events(
            MetricEventType.AGENT_TASK_STARTED, since=since, until=until,
        ):
            if e.user_id:
                users_with_agent.add(e.user_id)
        total_devs = self._total_developers or len(
            self._collector.get_unique_users(since=since, until=until)
        )
        agent_usage = len(users_with_agent) / total_devs if total_devs > 0 else 0.0

        uds_docs = self._collector.count_events(
            MetricEventType.DOCUMENT_CREATED, since=since, until=until,
        )
        uds_valid = sum(
            1 for e in self._collector.get_events(
                MetricEventType.DOCUMENT_CREATED, since=since, until=until,
            )
            if e.data.get("uds_compliant", True)
        )
        doc_coverage = uds_valid / uds_docs if uds_docs > 0 else 0.0

        wf_steps = self._collector.count_events(
            MetricEventType.WORKFLOW_STEP_COMPLETED, since=since, until=until,
        )
        automated_steps = sum(
            1 for e in self._collector.get_events(
                MetricEventType.WORKFLOW_STEP_COMPLETED, since=since, until=until,
            )
            if e.data.get("automated", True)
        )
        automation_rate = automated_steps / wf_steps if wf_steps > 0 else 0.0

        return AdoptionMetrics(
            agent_usage_rate=agent_usage,
            uds_doc_coverage=doc_coverage,
            workflow_automation_rate=automation_rate,
        )

    def get_snapshots(
        self,
        period: MetricPeriod | None = None,
        limit: int = 100,
    ) -> list[MetricsSnapshot]:
        snapshots = self._snapshots
        if period is not None:
            snapshots = [s for s in snapshots if s.period == period]
        return snapshots[-limit:]

    def get_latest_snapshot(self) -> MetricsSnapshot | None:
        return self._snapshots[-1] if self._snapshots else None

    def compute_trend(
        self,
        metric_path: str,
        periods: int = 7,
        period: MetricPeriod = MetricPeriod.DAY,
    ) -> list[dict[str, Any]]:
        now = datetime.now(UTC)
        results = []
        for i in range(periods):
            if period == MetricPeriod.DAY:
                end = now - timedelta(days=i)
            else:
                end = now - timedelta(weeks=i)
            start = self._period_start(end, period)
            snapshot = MetricsSnapshot(
                timestamp=end,
                period=period,
                efficiency=self._compute_efficiency(start, end),
                quality=self._compute_quality(start, end),
                collaboration=self._compute_collaboration(start, end),
                adoption=self._compute_adoption(start, end),
            )
            value = self._resolve_metric_path(snapshot, metric_path)
            results.append({"timestamp": end.isoformat(), "value": value})
        results.reverse()
        return results

    def _resolve_metric_path(self, snapshot: MetricsSnapshot, path: str) -> Any:
        return resolve_metric_path(snapshot, path)
