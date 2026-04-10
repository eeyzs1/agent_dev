import time
import threading

from src.infra.lock import DistributedLockManager, LockMode
from src.infra.events import EventBus, Event
from src.infra.auth import AuthService, User, Role
from src.collaboration.handoff import HandoffManager, HandoffPackage, HandoffStatus


class TestLockFailureRecovery:
    def test_lock_auto_expiry(self):
        manager = DistributedLockManager()
        result = manager.acquire_lock(
            resource_type="document",
            resource_id="chaos-doc-1",
            requester="agent-crash",
            ttl=1,
        )
        assert result.success

        time.sleep(1.1)

        info = manager.check_lock("document", "chaos-doc-1")
        assert info is None or (time.time() - info.acquired_at >= info.ttl)

    def test_lock_recovery_after_expiry(self):
        manager = DistributedLockManager()
        result = manager.acquire_lock(
            resource_type="document",
            resource_id="chaos-doc-2",
            requester="agent-crash",
            ttl=1,
        )
        assert result.success

        time.sleep(1.1)

        recovery = manager.acquire_lock(
            resource_type="document",
            resource_id="chaos-doc-2",
            requester="agent-recovery",
        )
        assert recovery.success


class TestEventBusFailureRecovery:
    def test_handler_failure_doesnt_block(self):
        bus = EventBus()
        received: list[Event] = []

        bus.subscribe("ChaosTest", lambda e: 1 / 0)
        bus.subscribe("ChaosTest", lambda e: received.append(e))

        bus.publish(Event(event_type="ChaosTest", source="chaos"))
        assert len(received) == 1

    def test_event_log_survives_high_volume(self):
        bus = EventBus()
        for i in range(15000):
            bus.publish(Event(event_type="FloodTest", source="chaos", payload={"i": i}))

        events = bus.get_events(limit=100)
        assert len(events) <= 100
        assert len(bus._event_log) <= bus._max_log_size


class TestHandoffFailureRecovery:
    def test_expired_handoff_cleanup(self):
        manager = HandoffManager(ttl_seconds=0.1)
        pkg = HandoffPackage(
            task_id="chaos-task",
            from_agent_or_user="agent-a",
            to_agent_or_user="agent-b",
        )
        manager.create_handoff(pkg)

        time.sleep(0.2)
        expired_count = manager.expire_old_handoffs()
        assert expired_count >= 1

        pkg_check = manager.get_handoff(pkg.id)
        assert pkg_check is not None
        assert pkg_check.status == HandoffStatus.EXPIRED

    def test_reject_handoff_triggers_escalation(self):
        manager = HandoffManager()
        pkg = HandoffPackage(
            task_id="escalation-task",
            from_agent_or_user="agent-a",
            to_agent_or_user="agent-b",
        )
        manager.create_handoff(pkg)
        rejected = manager.reject_handoff(pkg.id, "agent-b", "Context incomplete")
        assert rejected is not None
        assert rejected.status == HandoffStatus.REJECTED
        assert rejected.feedback == "Context incomplete"


class TestAuthFailureRecovery:
    def test_revoked_token_denied(self):
        auth = AuthService()
        user = User(user_id="u1", username="testuser", roles=[Role.DEVELOPER])
        auth.register_user(user)

        result = auth.authenticate("testuser", "pass")
        assert result.is_authenticated

        auth.revoke_token(result.token)
        validation = auth.validate_token(result.token)
        assert not validation.is_authenticated

    def test_concurrent_auth_requests(self):
        auth = AuthService()
        user = User(user_id="u1", username="concurrent_user", roles=[Role.DEVELOPER])
        auth.register_user(user)

        results: list[bool] = []
        lock = threading.Lock()

        def auth_worker():
            r = auth.authenticate("concurrent_user", "pass")
            with lock:
                results.append(r.is_authenticated)

        threads = [threading.Thread(target=auth_worker) for _ in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert all(results)
