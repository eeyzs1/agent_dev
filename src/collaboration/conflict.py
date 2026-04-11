from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class ConflictType(StrEnum):
    WRITE_WRITE = "write_write"
    HUMAN_AGENT = "human_agent"
    AGENT_AGENT = "agent_agent"
    ASYNC_CONFLICT = "async_conflict"
    INDEX_CONFLICT = "index_conflict"


class ResolutionStrategy(StrEnum):
    AUTO_MERGED = "auto_merged"
    MANUAL = "manual"
    HUMAN_WINS = "human_wins"
    PRIORITY_QUEUE = "priority_queue"
    LAST_WRITE_WINS = "last_write_wins"


@dataclass
class Conflict:
    id: str = ""
    conflict_type: ConflictType = ConflictType.WRITE_WRITE
    resource_type: str = ""
    resource_id: str = ""
    base_version: str = ""
    their_version: str = ""
    our_version: str = ""
    their_holder: str = ""
    our_holder: str = ""
    detected_at: float = field(default_factory=time.time)
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if not self.id:
            raw = f"{self.resource_type}:{self.resource_id}:{time.time()}"
            hash_val = hashlib.md5(raw.encode()).hexdigest()[:12]
            self.id = f"conflict-{hash_val}"


@dataclass
class Resolution:
    strategy: ResolutionStrategy
    merged_content: str = ""
    conflict_markers: list[dict[str, Any]] = field(default_factory=list)
    notification: str = ""
    action: str = ""
    agent_state: str = ""
    resume_condition: str = ""
    winner: str = ""


class ConflictDetector:
    def __init__(self) -> None:
        self._version_store: dict[str, str] = {}

    def register_version(self, resource_type: str, resource_id: str, content: str) -> str:
        key = f"{resource_type}:{resource_id}"
        version_hash = hashlib.md5(content.encode()).hexdigest()
        self._version_store[key] = version_hash
        return version_hash

    def check_conflict(
        self,
        resource_type: str,
        resource_id: str,
        base_version: str,
        new_content: str,
        modifier: str,
        modifier_type: str = "agent",
    ) -> Conflict | None:
        key = f"{resource_type}:{resource_id}"
        current_version = self._version_store.get(key)

        if current_version and current_version != base_version:
            conflict_type = self._classify_conflict(modifier_type)
            return Conflict(
                conflict_type=conflict_type,
                resource_type=resource_type,
                resource_id=resource_id,
                base_version=base_version,
                their_version=current_version,
                our_version=hashlib.md5(new_content.encode()).hexdigest(),
                their_holder="unknown",
                our_holder=modifier,
            )
        return None

    def detect_write_write_conflict(
        self,
        resource_type: str,
        resource_id: str,
        content_a: str,
        content_b: str,
        holder_a: str = "a",
        holder_b: str = "b",
    ) -> Conflict | None:
        hash_a = hashlib.md5(content_a.encode()).hexdigest()
        hash_b = hashlib.md5(content_b.encode()).hexdigest()

        if hash_a != hash_b:
            return Conflict(
                conflict_type=ConflictType.WRITE_WRITE,
                resource_type=resource_type,
                resource_id=resource_id,
                their_version=hash_a,
                our_version=hash_b,
                their_holder=holder_a,
                our_holder=holder_b,
            )
        return None

    def resolve(self, conflict: Conflict) -> Resolution:
        resolver_map = {
            ConflictType.WRITE_WRITE: self._resolve_write_write,
            ConflictType.HUMAN_AGENT: self._resolve_human_agent,
            ConflictType.AGENT_AGENT: self._resolve_agent_agent,
            ConflictType.ASYNC_CONFLICT: self._resolve_async,
            ConflictType.INDEX_CONFLICT: self._resolve_index,
        }
        resolver = resolver_map.get(conflict.conflict_type, self._resolve_write_write)
        return resolver(conflict)

    def _classify_conflict(self, modifier_type: str) -> ConflictType:
        if modifier_type == "human":
            return ConflictType.HUMAN_AGENT
        elif modifier_type == "agent":
            return ConflictType.AGENT_AGENT
        return ConflictType.WRITE_WRITE

    def _resolve_write_write(self, conflict: Conflict) -> Resolution:
        return Resolution(
            strategy=ResolutionStrategy.MANUAL,
            notification=f"Write-write conflict on {conflict.resource_type}:{conflict.resource_id}",
            action="require_manual_merge",
        )

    def _resolve_human_agent(self, conflict: Conflict) -> Resolution:
        return Resolution(
            strategy=ResolutionStrategy.HUMAN_WINS,
            action="pause_agent",
            agent_state="suspended",
            resume_condition="human_edit_complete",
            notification=f"Agent {conflict.our_holder} paused, human edit takes priority",
            winner=conflict.their_holder,
        )

    def _resolve_agent_agent(self, conflict: Conflict) -> Resolution:
        return Resolution(
            strategy=ResolutionStrategy.PRIORITY_QUEUE,
            action="serialize_execution",
            notification=(
                f"Agent conflict, queuing {conflict.our_holder} "
                f"after {conflict.their_holder}"
            ),
            winner=conflict.their_holder,
        )

    def _resolve_async(self, conflict: Conflict) -> Resolution:
        return Resolution(
            strategy=ResolutionStrategy.MANUAL,
            notification=f"Async conflict on {conflict.resource_type}:{conflict.resource_id}",
            action="require_review",
        )

    def _resolve_index(self, conflict: Conflict) -> Resolution:
        return Resolution(
            strategy=ResolutionStrategy.LAST_WRITE_WINS,
            notification="Index conflict resolved by last-write-wins",
            winner=conflict.our_holder,
        )
