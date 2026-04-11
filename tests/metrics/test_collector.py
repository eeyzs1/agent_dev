import threading
from datetime import datetime, timedelta, timezone

from src.metrics.collector import MetricEvent, MetricEventType, MetricsCollector


class TestMetricEvent:
    def test_create_event(self):
        event = MetricEvent(event_type=MetricEventType.AGENT_TASK_STARTED)
        assert event.event_type == MetricEventType.AGENT_TASK_STARTED
        assert event.region == "default"
        assert event.data == {}

    def test_event_to_dict(self):
        event = MetricEvent(
            event_type=MetricEventType.CODE_GENERATED,
            source="codegen_agent",
            region="ap-east",
            agent_id="agent-001",
            data={"lines": 150},
        )
        d = event.to_dict()
        assert d["event_type"] == "code_generated"
        assert d["source"] == "codegen_agent"
        assert d["region"] == "ap-east"
        assert d["agent_id"] == "agent-001"
        assert d["data"]["lines"] == 150

    def test_event_from_dict(self):
        d = {
            "event_type": "code_accepted",
            "timestamp": "2025-06-01T12:00:00+00:00",
            "source": "review",
            "region": "eu-west",
            "data": {"accepted_lines": 100},
        }
        event = MetricEvent.from_dict(d)
        assert event.event_type == MetricEventType.CODE_ACCEPTED
        assert event.region == "eu-west"
        assert event.data["accepted_lines"] == 100

    def test_event_roundtrip(self):
        original = MetricEvent(
            event_type=MetricEventType.WORKFLOW_COMPLETED,
            source="orchestrator",
            tenant_id="tenant-1",
            workflow_id="wf-001",
        )
        restored = MetricEvent.from_dict(original.to_dict())
        assert restored.event_type == original.event_type
        assert restored.source == original.source
        assert restored.tenant_id == original.tenant_id
        assert restored.workflow_id == original.workflow_id


class TestMetricsCollector:
    def test_record_event(self):
        collector = MetricsCollector()
        event = collector.record_event(
            MetricEventType.AGENT_TASK_STARTED,
            agent_id="agent-1",
            agent_type="requirement",
        )
        assert event.event_type == MetricEventType.AGENT_TASK_STARTED
        assert event.agent_id == "agent-1"
        assert collector.event_count == 1

    def test_record_multiple_events(self):
        collector = MetricsCollector()
        for i in range(10):
            collector.record_event(
                MetricEventType.AGENT_TASK_COMPLETED,
                agent_id=f"agent-{i}",
            )
        assert collector.event_count == 10

    def test_get_events_by_type(self):
        collector = MetricsCollector()
        collector.record_event(MetricEventType.AGENT_TASK_STARTED)
        collector.record_event(MetricEventType.AGENT_TASK_COMPLETED)
        collector.record_event(MetricEventType.AGENT_TASK_STARTED)
        events = collector.get_events(event_type=MetricEventType.AGENT_TASK_STARTED)
        assert len(events) == 2

    def test_get_events_by_region(self):
        collector = MetricsCollector()
        collector.record_event(MetricEventType.CODE_GENERATED, region="ap-east")
        collector.record_event(MetricEventType.CODE_GENERATED, region="eu-west")
        collector.record_event(MetricEventType.CODE_GENERATED, region="ap-east")
        events = collector.get_events(region="ap-east")
        assert len(events) == 2

    def test_get_events_by_tenant(self):
        collector = MetricsCollector()
        collector.record_event(MetricEventType.DOCUMENT_CREATED, tenant_id="t1")
        collector.record_event(MetricEventType.DOCUMENT_CREATED, tenant_id="t2")
        events = collector.get_events(tenant_id="t1")
        assert len(events) == 1

    def test_get_events_time_filter(self):
        collector = MetricsCollector()
        now = datetime.now(timezone.utc)
        old_event = MetricEvent(
            event_type=MetricEventType.AGENT_TASK_STARTED,
            timestamp=now - timedelta(hours=2),
        )
        collector.record(old_event)
        collector.record_event(MetricEventType.AGENT_TASK_STARTED)
        recent = collector.get_events(since=now - timedelta(hours=1))
        assert len(recent) == 1

    def test_count_events(self):
        collector = MetricsCollector()
        collector.record_event(MetricEventType.CODE_GENERATED)
        collector.record_event(MetricEventType.CODE_GENERATED)
        collector.record_event(MetricEventType.CODE_ACCEPTED)
        assert collector.count_events(MetricEventType.CODE_GENERATED) == 2
        assert collector.count_events(MetricEventType.CODE_ACCEPTED) == 1

    def test_get_unique_users(self):
        collector = MetricsCollector()
        collector.record_event(MetricEventType.AGENT_TASK_STARTED, user_id="user-1")
        collector.record_event(MetricEventType.AGENT_TASK_STARTED, user_id="user-2")
        collector.record_event(MetricEventType.AGENT_TASK_STARTED, user_id="user-1")
        users = collector.get_unique_users()
        assert users == {"user-1", "user-2"}

    def test_get_unique_agents(self):
        collector = MetricsCollector()
        collector.record_event(MetricEventType.AGENT_TASK_STARTED, agent_id="a1")
        collector.record_event(MetricEventType.AGENT_TASK_STARTED, agent_id="a2")
        agents = collector.get_unique_agents()
        assert agents == {"a1", "a2"}

    def test_max_events_limit(self):
        collector = MetricsCollector(max_events=5)
        for i in range(10):
            collector.record_event(MetricEventType.AGENT_TASK_STARTED, data={"i": i})
        assert collector.event_count == 5

    def test_clear_events(self):
        collector = MetricsCollector()
        collector.record_event(MetricEventType.AGENT_TASK_STARTED)
        collector.record_event(MetricEventType.AGENT_TASK_COMPLETED)
        collector.clear()
        assert collector.event_count == 0

    def test_get_event_type_counts(self):
        collector = MetricsCollector()
        collector.record_event(MetricEventType.AGENT_TASK_STARTED)
        collector.record_event(MetricEventType.AGENT_TASK_STARTED)
        collector.record_event(MetricEventType.CODE_GENERATED)
        counts = collector.get_event_type_counts()
        assert counts["agent_task_started"] == 2
        assert counts["code_generated"] == 1

    def test_subscribe_and_notify(self):
        collector = MetricsCollector()
        received = []

        class MockSubscriber:
            def on_metric_event(self, event):
                received.append(event)

        sub = MockSubscriber()
        collector.subscribe(sub)
        collector.record_event(MetricEventType.AGENT_TASK_STARTED)
        assert len(received) == 1
        assert received[0].event_type == MetricEventType.AGENT_TASK_STARTED

    def test_unsubscribe(self):
        collector = MetricsCollector()
        received = []

        class MockSubscriber:
            def on_metric_event(self, event):
                received.append(event)

        sub = MockSubscriber()
        collector.subscribe(sub)
        collector.record_event(MetricEventType.AGENT_TASK_STARTED)
        collector.unsubscribe(sub)
        collector.record_event(MetricEventType.AGENT_TASK_COMPLETED)
        assert len(received) == 1

    def test_thread_safety(self):
        collector = MetricsCollector()
        errors = []

        def writer():
            try:
                for _ in range(100):
                    collector.record_event(MetricEventType.AGENT_TASK_STARTED)
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=writer) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert len(errors) == 0
        assert collector.event_count == 500

    def test_get_events_with_limit(self):
        collector = MetricsCollector()
        for i in range(20):
            collector.record_event(MetricEventType.AGENT_TASK_STARTED, data={"i": i})
        events = collector.get_events(limit=5)
        assert len(events) == 5
