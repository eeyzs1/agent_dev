from src.infra.events import EventBus, Event, EventSeverity


class TestEvent:
    def test_create_event(self):
        event = Event(
            event_type="AgentTaskStarted",
            source="requirement_analysis_agent",
            source_region="ap-east",
            payload={"task_id": "task-1"},
        )
        assert event.event_type == "AgentTaskStarted"
        assert event.source == "requirement_analysis_agent"
        assert event.severity == EventSeverity.INFO

    def test_event_to_dict(self):
        event = Event(event_type="TestEvent", source="test", payload={"key": "value"})
        d = event.to_dict()
        assert d["event_type"] == "TestEvent"
        assert d["payload"]["key"] == "value"

    def test_event_from_dict(self):
        data = {
            "id": "evt-1",
            "event_type": "TestEvent",
            "source": "test",
            "source_region": "us-east",
            "timestamp": 1000.0,
            "payload": {},
            "severity": "warning",
            "correlation_id": "",
            "causation_id": "",
        }
        event = Event.from_dict(data)
        assert event.severity == EventSeverity.WARNING

    def test_event_to_json(self):
        event = Event(event_type="TestEvent", source="test")
        json_str = event.to_json()
        assert "TestEvent" in json_str


class TestEventBus:
    def setup_method(self):
        self.bus = EventBus()

    def test_subscribe_and_publish(self):
        received: list[Event] = []
        self.bus.subscribe("TestEvent", lambda e: received.append(e))
        event = Event(event_type="TestEvent", source="test")
        self.bus.publish(event)
        assert len(received) == 1
        assert received[0].id == event.id

    def test_multiple_handlers(self):
        received_a: list[Event] = []
        received_b: list[Event] = []
        self.bus.subscribe("TestEvent", lambda e: received_a.append(e))
        self.bus.subscribe("TestEvent", lambda e: received_b.append(e))
        self.bus.publish(Event(event_type="TestEvent", source="test"))
        assert len(received_a) == 1
        assert len(received_b) == 1

    def test_unsubscribe(self):
        received: list[Event] = []
        handler = lambda e: received.append(e)
        self.bus.subscribe("TestEvent", handler)
        self.bus.unsubscribe("TestEvent", handler)
        self.bus.publish(Event(event_type="TestEvent", source="test"))
        assert len(received) == 0

    def test_wildcard_handler(self):
        received: list[Event] = []
        self.bus.subscribe("*", lambda e: received.append(e))
        self.bus.publish(Event(event_type="EventA", source="test"))
        self.bus.publish(Event(event_type="EventB", source="test"))
        assert len(received) == 2

    def test_no_handler_no_error(self):
        self.bus.publish(Event(event_type="UnknownEvent", source="test"))

    def test_handler_exception_doesnt_break_others(self):
        received: list[Event] = []
        self.bus.subscribe("TestEvent", lambda e: 1 / 0)
        self.bus.subscribe("TestEvent", lambda e: received.append(e))
        self.bus.publish(Event(event_type="TestEvent", source="test"))
        assert len(received) == 1

    def test_event_log(self):
        self.bus.publish(Event(event_type="EventA", source="test"))
        self.bus.publish(Event(event_type="EventB", source="test"))
        events = self.bus.get_events()
        assert len(events) == 2

    def test_get_events_by_type(self):
        self.bus.publish(Event(event_type="EventA", source="test"))
        self.bus.publish(Event(event_type="EventB", source="test"))
        events = self.bus.get_events(event_type="EventA")
        assert len(events) == 1

    def test_get_events_by_source(self):
        self.bus.publish(Event(event_type="EventA", source="src1"))
        self.bus.publish(Event(event_type="EventB", source="src2"))
        events = self.bus.get_events(source="src1")
        assert len(events) == 1

    def test_create_event_helper(self):
        event = self.bus.create_event(
            event_type="TestEvent",
            source="test",
            payload={"key": "value"},
            source_region="ap-east",
        )
        assert event.event_type == "TestEvent"
        assert event.payload["key"] == "value"

    def test_topic_routing(self):
        assert self.bus._get_topic_for_event(Event(event_type="AgentTaskStarted", source="")) == "agent-events"
        assert self.bus._get_topic_for_event(Event(event_type="HandoffInitiated", source="")) == "handoff-events"
        assert self.bus._get_topic_for_event(Event(event_type="ConflictDetected", source="")) == "conflict-events"
        assert self.bus._get_topic_for_event(Event(event_type="UserNotification", source="")) == "notification-events"
        assert self.bus._get_topic_for_event(Event(event_type="RandomEvent", source="")) == "system-events"
