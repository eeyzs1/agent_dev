from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class LockMode(str, Enum):
    EXCLUSIVE = "exclusive"
    SHARED = "shared"


@dataclass
class LockResult:
    success: bool
    lock_id: str = ""
    lock_key: str = ""
    holder: str = ""
    ttl_seconds: float = 0.0
    conflict_with: str = ""
    retry_after_seconds: float = 0.0
    acquired_at: float = 0.0

    @property
    def is_held(self) -> bool:
        return self.success and bool(self.lock_id)


@dataclass
class LockInfo:
    key: str
    holder: str
    mode: LockMode
    acquired_at: float
    ttl: float
    lock_id: str


LOCK_HIERARCHY: dict[str, dict[str, Any]] = {
    "project": {"ttl": 3600, "description": "Project-level lock"},
    "document": {"ttl": 1800, "description": "Document-level lock"},
    "code_module": {"ttl": 600, "description": "Code module-level lock"},
    "agent_instance": {"ttl": 300, "description": "Agent instance-level lock"},
}


class DistributedLockManager:
    def __init__(self, redis_client: Any = None) -> None:
        self._redis = redis_client
        self._local_locks: dict[str, LockInfo] = {}

    def _get_redis(self) -> Any:
        if self._redis is not None:
            return self._redis
        return None

    def acquire_lock(
        self,
        resource_type: str,
        resource_id: str,
        requester: str,
        mode: LockMode = LockMode.EXCLUSIVE,
        ttl: Optional[int] = None,
        timeout: float = 0.0,
        retry_interval: float = 0.1,
    ) -> LockResult:
        lock_key = f"lock:{resource_type}:{resource_id}"
        lock_id = str(uuid.uuid4())
        effective_ttl = ttl or LOCK_HIERARCHY.get(resource_type, {}).get("ttl", 300)

        if mode == LockMode.SHARED:
            return self._acquire_shared_lock(lock_key, lock_id, requester, effective_ttl)

        deadline = time.time() + timeout if timeout > 0 else 0

        while True:
            result = self._try_acquire_exclusive(lock_key, lock_id, requester, effective_ttl)
            if result.success:
                return result

            if deadline > 0 and time.time() >= deadline:
                return result

            if timeout <= 0:
                return result

            time.sleep(retry_interval)

    def release_lock(self, lock_id: str, requester: str) -> bool:
        for key, info in list(self._local_locks.items()):
            if info.lock_id == lock_id:
                if info.holder != requester:
                    return False
                del self._local_locks[key]

                redis = self._get_redis()
                if redis:
                    stored = redis.get(key)
                    if stored and stored.decode() == lock_id:
                        redis.delete(key)

                return True

        redis = self._get_redis()
        if redis:
            for pattern_key in redis.scan_iter("lock:*"):
                stored = redis.get(pattern_key)
                if stored and stored.decode() == lock_id:
                    redis.delete(pattern_key)
                    return True

        return False

    def extend_lock(self, lock_id: str, additional_ttl: int) -> bool:
        for key, info in self._local_locks.items():
            if info.lock_id == lock_id:
                self._local_locks[key] = LockInfo(
                    key=key,
                    holder=info.holder,
                    mode=info.mode,
                    acquired_at=info.acquired_at,
                    ttl=info.ttl + additional_ttl,
                    lock_id=info.lock_id,
                )
                redis = self._get_redis()
                if redis:
                    redis.expire(key, additional_ttl)
                return True
        return False

    def check_lock(self, resource_type: str, resource_id: str) -> Optional[LockInfo]:
        lock_key = f"lock:{resource_type}:{resource_id}"

        if lock_key in self._local_locks:
            info = self._local_locks[lock_key]
            if time.time() - info.acquired_at < info.ttl:
                return info
            del self._local_locks[lock_key]

        redis = self._get_redis()
        if redis:
            stored = redis.get(lock_key)
            if stored:
                return LockInfo(
                    key=lock_key,
                    holder=stored.decode(),
                    mode=LockMode.EXCLUSIVE,
                    acquired_at=time.time(),
                    ttl=float(redis.ttl(lock_key) or 0),
                    lock_id=stored.decode(),
                )

        return None

    def _try_acquire_exclusive(
        self, key: str, lock_id: str, requester: str, ttl: int
    ) -> LockResult:
        redis = self._get_redis()

        if redis:
            acquired = redis.set(key, lock_id, nx=True, ex=ttl)
            if acquired:
                self._local_locks[key] = LockInfo(
                    key=key,
                    holder=requester,
                    mode=LockMode.EXCLUSIVE,
                    acquired_at=time.time(),
                    ttl=float(ttl),
                    lock_id=lock_id,
                )
                return LockResult(
                    success=True,
                    lock_id=lock_id,
                    lock_key=key,
                    holder=requester,
                    ttl_seconds=float(ttl),
                    acquired_at=time.time(),
                )
            current = redis.get(key)
            ttl_remaining = redis.ttl(key) or 0
            return LockResult(
                success=False,
                lock_key=key,
                conflict_with=current.decode() if current else "unknown",
                retry_after_seconds=float(ttl_remaining),
            )

        if key in self._local_locks:
            info = self._local_locks[key]
            if time.time() - info.acquired_at < info.ttl:
                return LockResult(
                    success=False,
                    lock_key=key,
                    conflict_with=info.holder,
                    retry_after_seconds=info.ttl - (time.time() - info.acquired_at),
                )
            del self._local_locks[key]

        self._local_locks[key] = LockInfo(
            key=key,
            holder=requester,
            mode=LockMode.EXCLUSIVE,
            acquired_at=time.time(),
            ttl=float(ttl),
            lock_id=lock_id,
        )
        return LockResult(
            success=True,
            lock_id=lock_id,
            lock_key=key,
            holder=requester,
            ttl_seconds=float(ttl),
            acquired_at=time.time(),
        )

    def _acquire_shared_lock(
        self, key: str, lock_id: str, requester: str, ttl: int
    ) -> LockResult:
        shared_key = f"{key}:shared:{requester}"
        redis = self._get_redis()

        if redis:
            acquired = redis.set(shared_key, lock_id, nx=True, ex=ttl)
            if acquired:
                self._local_locks[shared_key] = LockInfo(
                    key=shared_key,
                    holder=requester,
                    mode=LockMode.SHARED,
                    acquired_at=time.time(),
                    ttl=float(ttl),
                    lock_id=lock_id,
                )
                return LockResult(
                    success=True,
                    lock_id=lock_id,
                    lock_key=shared_key,
                    holder=requester,
                    ttl_seconds=float(ttl),
                    acquired_at=time.time(),
                )
            return LockResult(
                success=False,
                lock_key=shared_key,
                conflict_with=requester,
                retry_after_seconds=float(ttl),
            )

        self._local_locks[shared_key] = LockInfo(
            key=shared_key,
            holder=requester,
            mode=LockMode.SHARED,
            acquired_at=time.time(),
            ttl=float(ttl),
            lock_id=lock_id,
        )
        return LockResult(
            success=True,
            lock_id=lock_id,
            lock_key=shared_key,
            holder=requester,
            ttl_seconds=float(ttl),
            acquired_at=time.time(),
        )
