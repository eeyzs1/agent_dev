import time
import threading
import statistics

from src.infra.lock import DistributedLockManager, LockMode
from src.infra.events import EventBus, Event
from src.uds.validator import UDSValidator
from src.adapters.markdown import MarkdownAdapter


SAMPLE_PRD = """# 基准测试PRD

## 需求

- 用户可以注册账号
- 用户可以登录系统
- 用户可以修改密码
- 管理员可以管理用户

## 数据模型

| 字段 | 类型 | 必填 | 描述 |
|------|------|------|------|
| id | string | true | 主键 |
| name | string | true | 名称 |
| email | string | true | 邮箱 |

## API

POST /api/v1/register
POST /api/v1/login
PUT /api/v1/password
"""


class TestLockPerformance:
    def test_lock_acquire_release_latency(self):
        manager = DistributedLockManager()
        latencies: list[float] = []

        for i in range(100):
            start = time.perf_counter()
            result = manager.acquire_lock(
                resource_type="document",
                resource_id=f"perf-doc-{i}",
                requester=f"agent-{i}",
            )
            manager.release_lock(result.lock_id, f"agent-{i}")
            latencies.append((time.perf_counter() - start) * 1000)

        avg = statistics.mean(latencies)
        p99 = sorted(latencies)[98]
        assert avg < 10.0, f"Average lock latency {avg:.2f}ms exceeds 10ms"
        assert p99 < 50.0, f"P99 lock latency {p99:.2f}ms exceeds 50ms"

    def test_concurrent_lock_throughput(self):
        manager = DistributedLockManager()
        success_count = 0
        lock = threading.Lock()

        def try_acquire(worker_id: int):
            nonlocal success_count
            result = manager.acquire_lock(
                resource_type="document",
                resource_id=f"perf-doc-{worker_id}",
                requester=f"worker-{worker_id}",
            )
            if result.success:
                with lock:
                    success_count += 1
                manager.release_lock(result.lock_id, f"worker-{worker_id}")

        start = time.perf_counter()
        threads = [threading.Thread(target=try_acquire, args=(i,)) for i in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        elapsed = time.perf_counter() - start

        assert success_count == 20
        assert elapsed < 5.0, f"20 lock operations took {elapsed:.2f}s, exceeds 5s"


class TestEventBusPerformance:
    def test_event_publish_latency(self):
        bus = EventBus()
        latencies: list[float] = []

        received: list[Event] = []
        bus.subscribe("PerfTest", lambda e: received.append(e))

        for i in range(100):
            event = Event(event_type="PerfTest", source="bench", payload={"i": i})
            start = time.perf_counter()
            bus.publish(event)
            latencies.append((time.perf_counter() - start) * 1000)

        avg = statistics.mean(latencies)
        p99 = sorted(latencies)[98]
        assert avg < 5.0, f"Average event publish latency {avg:.2f}ms exceeds 5ms"
        assert len(received) == 100

    def test_event_throughput(self):
        bus = EventBus()
        count = 0

        def handler(e: Event):
            nonlocal count
            count += 1

        bus.subscribe("ThroughputTest", handler)

        start = time.perf_counter()
        for i in range(1000):
            bus.publish(Event(event_type="ThroughputTest", source="bench"))
        elapsed = time.perf_counter() - start

        throughput = count / elapsed
        assert count == 1000
        assert throughput > 10000, f"Throughput {throughput:.0f} events/s below 10000/s"


class TestValidatorPerformance:
    def test_validation_latency(self):
        validator = UDSValidator()
        data = {
            "document_type": "PRD",
            "metadata": {"id": "PRD-perf-001", "title": "Performance Test PRD", "author": "bench"},
            "requirements": [
                {
                    "id": f"REQ-{i}",
                    "title": f"Requirement {i}",
                    "description": f"Description for requirement {i}",
                    "acceptance_criteria": [{"criterion": f"AC {i}"}],
                }
                for i in range(50)
            ],
        }

        latencies: list[float] = []
        for _ in range(100):
            start = time.perf_counter()
            result = validator.validate(data)
            latencies.append((time.perf_counter() - start) * 1000)
            assert result.is_valid

        avg = statistics.mean(latencies)
        p99 = sorted(latencies)[98]
        assert avg < 50.0, f"Average validation latency {avg:.2f}ms exceeds 50ms"
        assert p99 < 100.0, f"P99 validation latency {p99:.2f}ms exceeds 100ms"


class TestAdapterPerformance:
    def test_markdown_adapt_latency(self):
        adapter = MarkdownAdapter()
        latencies: list[float] = []

        for _ in range(50):
            start = time.perf_counter()
            doc, result = adapter.adapt(SAMPLE_PRD)
            latencies.append((time.perf_counter() - start) * 1000)
            assert result.is_valid

        avg = statistics.mean(latencies)
        p99 = sorted(latencies)[48]
        assert avg < 100.0, f"Average markdown adapt latency {avg:.2f}ms exceeds 100ms"
