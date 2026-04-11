from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class HandoffStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    MODIFIED = "modified"
    EXPIRED = "expired"


@dataclass
class HandoffPackage:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    task_id: str = ""
    from_agent_or_user: str = ""
    from_region: str = ""
    from_timezone: str = "UTC"
    to_agent_or_user: str = ""
    to_region: str = ""
    to_timezone: str = "UTC"
    artifacts: dict[str, str] = field(default_factory=dict)
    context_snapshot: dict[str, Any] = field(default_factory=dict)
    open_questions: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    decisions_made: list[str] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    expected_start: float = 0.0
    status: HandoffStatus = HandoffStatus.PENDING
    accepted_at: float | None = None
    accepted_by: str = ""
    feedback: str = ""
    version: str = "1.0"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "task_id": self.task_id,
            "from_agent_or_user": self.from_agent_or_user,
            "from_region": self.from_region,
            "from_timezone": self.from_timezone,
            "to_agent_or_user": self.to_agent_or_user,
            "to_region": self.to_region,
            "to_timezone": self.to_timezone,
            "artifacts": self.artifacts,
            "context_snapshot": self.context_snapshot,
            "open_questions": self.open_questions,
            "assumptions": self.assumptions,
            "decisions_made": self.decisions_made,
            "created_at": self.created_at,
            "expected_start": self.expected_start,
            "status": self.status.value,
            "accepted_at": self.accepted_at,
            "accepted_by": self.accepted_by,
            "feedback": self.feedback,
            "version": self.version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HandoffPackage:
        data_copy = dict(data)
        if "status" in data_copy and isinstance(data_copy["status"], str):
            data_copy["status"] = HandoffStatus(data_copy["status"])
        return cls(**data_copy)

    @property
    def integrity_hash(self) -> str:
        content = json.dumps(self.context_snapshot, sort_keys=True)
        return hashlib.sha256(content.encode()).hexdigest()[:16]


class HandoffManager:
    def __init__(self, ttl_seconds: float = 86400 * 7) -> None:
        self._packages: dict[str, HandoffPackage] = {}
        self._ttl = ttl_seconds

    def create_handoff(self, package: HandoffPackage) -> HandoffPackage:
        self._packages[package.id] = package
        return package

    def accept_handoff(
        self,
        package_id: str,
        accepted_by: str,
        feedback: str = "",
    ) -> HandoffPackage | None:
        pkg = self._packages.get(package_id)
        if not pkg:
            return None
        if pkg.status != HandoffStatus.PENDING:
            return None

        pkg.status = HandoffStatus.ACCEPTED
        pkg.accepted_at = time.time()
        pkg.accepted_by = accepted_by
        pkg.feedback = feedback
        return pkg

    def reject_handoff(
        self,
        package_id: str,
        rejected_by: str,
        feedback: str = "",
    ) -> HandoffPackage | None:
        pkg = self._packages.get(package_id)
        if not pkg:
            return None
        if pkg.status != HandoffStatus.PENDING:
            return None

        pkg.status = HandoffStatus.REJECTED
        pkg.accepted_by = rejected_by
        pkg.feedback = feedback
        return pkg

    def get_handoff(self, package_id: str) -> HandoffPackage | None:
        return self._packages.get(package_id)

    def list_pending_handoffs(self, for_agent_or_user: str = "") -> list[HandoffPackage]:
        pending = [p for p in self._packages.values() if p.status == HandoffStatus.PENDING]
        if for_agent_or_user:
            pending = [p for p in pending if p.to_agent_or_user == for_agent_or_user]
        return sorted(pending, key=lambda p: p.created_at)

    def list_handoffs_by_task(self, task_id: str) -> list[HandoffPackage]:
        return [p for p in self._packages.values() if p.task_id == task_id]

    def expire_old_handoffs(self) -> int:
        now = time.time()
        expired_count = 0
        for pkg in list(self._packages.values()):
            if pkg.status == HandoffStatus.PENDING and (now - pkg.created_at) > self._ttl:
                pkg.status = HandoffStatus.EXPIRED
                expired_count += 1
        return expired_count

    def verify_integrity(self, package_id: str) -> bool:
        pkg = self._packages.get(package_id)
        if not pkg:
            return False
        current_hash = pkg.integrity_hash
        return bool(current_hash)
