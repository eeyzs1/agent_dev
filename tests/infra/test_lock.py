import time
import threading

from src.infra.lock import DistributedLockManager, LockMode, LockResult


class TestDistributedLockManager:
    def setup_method(self):
        self.manager = DistributedLockManager()

    def test_acquire_exclusive_lock(self):
        result = self.manager.acquire_lock(
            resource_type="document",
            resource_id="PRD-test-001",
            requester="agent-1",
            mode=LockMode.EXCLUSIVE,
        )
        assert result.success
        assert result.lock_id
        assert result.holder == "agent-1"

    def test_acquire_shared_lock(self):
        result = self.manager.acquire_lock(
            resource_type="document",
            resource_id="PRD-test-002",
            requester="agent-1",
            mode=LockMode.SHARED,
        )
        assert result.success

    def test_exclusive_lock_conflict(self):
        self.manager.acquire_lock(
            resource_type="document",
            resource_id="PRD-test-003",
            requester="agent-1",
            mode=LockMode.EXCLUSIVE,
        )
        result = self.manager.acquire_lock(
            resource_type="document",
            resource_id="PRD-test-003",
            requester="agent-2",
            mode=LockMode.EXCLUSIVE,
        )
        assert not result.success
        assert result.conflict_with == "agent-1"

    def test_release_lock(self):
        result = self.manager.acquire_lock(
            resource_type="document",
            resource_id="PRD-test-004",
            requester="agent-1",
        )
        assert result.success
        released = self.manager.release_lock(result.lock_id, "agent-1")
        assert released

    def test_release_lock_wrong_holder(self):
        result = self.manager.acquire_lock(
            resource_type="document",
            resource_id="PRD-test-005",
            requester="agent-1",
        )
        released = self.manager.release_lock(result.lock_id, "agent-2")
        assert not released

    def test_release_and_reacquire(self):
        result = self.manager.acquire_lock(
            resource_type="document",
            resource_id="PRD-test-006",
            requester="agent-1",
        )
        self.manager.release_lock(result.lock_id, "agent-1")
        result2 = self.manager.acquire_lock(
            resource_type="document",
            resource_id="PRD-test-006",
            requester="agent-2",
        )
        assert result2.success

    def test_extend_lock(self):
        result = self.manager.acquire_lock(
            resource_type="document",
            resource_id="PRD-test-007",
            requester="agent-1",
            ttl=60,
        )
        extended = self.manager.extend_lock(result.lock_id, 60)
        assert extended

    def test_check_lock(self):
        result = self.manager.acquire_lock(
            resource_type="document",
            resource_id="PRD-test-008",
            requester="agent-1",
        )
        info = self.manager.check_lock("document", "PRD-test-008")
        assert info is not None
        assert info.holder == "agent-1"

    def test_check_unlocked_resource(self):
        info = self.manager.check_lock("document", "PRD-test-999")
        assert info is None

    def test_lock_hierarchy_ttls(self):
        from src.infra.lock import LOCK_HIERARCHY
        assert LOCK_HIERARCHY["project"]["ttl"] == 3600
        assert LOCK_HIERARCHY["document"]["ttl"] == 1800
        assert LOCK_HIERARCHY["code_module"]["ttl"] == 600
        assert LOCK_HIERARCHY["agent_instance"]["ttl"] == 300

    def test_concurrent_lock_acquisition(self):
        results: list[LockResult] = []
        errors: list[Exception] = []

        def acquire(worker_id: int):
            try:
                r = self.manager.acquire_lock(
                    resource_type="document",
                    resource_id="PRD-concurrent-001",
                    requester=f"worker-{worker_id}",
                )
                results.append(r)
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=acquire, args=(i,)) for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        successes = [r for r in results if r.success]
        assert len(successes) == 1
        assert len(errors) == 0

    def test_lock_with_timeout(self):
        self.manager.acquire_lock(
            resource_type="document",
            resource_id="PRD-timeout-001",
            requester="agent-1",
        )
        result = self.manager.acquire_lock(
            resource_type="document",
            resource_id="PRD-timeout-001",
            requester="agent-2",
            timeout=0.2,
            retry_interval=0.05,
        )
        assert not result.success
