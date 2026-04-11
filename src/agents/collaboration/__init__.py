from __future__ import annotations

from typing import Any

from src.agents.base import AgentContext, AgentResult, BaseAgent, ToolRegistry
from src.collaboration.conflict import Conflict, ConflictDetector, ConflictType
from src.collaboration.handoff import (
    HandoffManager,
    HandoffPackage,
)
from src.collaboration.handoff import (
    HandoffStatus as HandoffStatus,
)
from src.collaboration.notifier import NotificationChannel, NotificationRouter
from src.collaboration.scheduler import TimezoneAwareScheduler
from src.infra.lock import DistributedLockManager, LockMode


class CollaborationAgent(BaseAgent):
    agent_type = "collaboration"
    description = "Manages cross-team, cross-timezone, cross-agent collaboration"

    def __init__(
        self,
        llm_client: Any = None,
        tool_registry: ToolRegistry | None = None,
        lock_manager: DistributedLockManager | None = None,
        handoff_manager: HandoffManager | None = None,
        conflict_detector: ConflictDetector | None = None,
        scheduler: TimezoneAwareScheduler | None = None,
        notifier: NotificationRouter | None = None,
        metrics_collector: Any | None = None,
    ) -> None:
        super().__init__(
            llm_client=llm_client,
            tool_registry=tool_registry,
            metrics_collector=metrics_collector,
        )
        self.lock_mgr = lock_manager or DistributedLockManager()
        self.handoff_mgr = handoff_manager or HandoffManager()
        self.conflict_detector = conflict_detector or ConflictDetector()
        self.scheduler = scheduler or TimezoneAwareScheduler()
        self.notifier = notifier or NotificationRouter()

        self.tools.register("check_availability", self._tool_check_availability)
        self.tools.register("schedule_handoff", self._tool_schedule_handoff)
        self.tools.register("detect_conflicts", self._tool_detect_conflicts)
        self.tools.register("create_handoff", self._tool_create_handoff)
        self.tools.register("acquire_lock", self._tool_acquire_lock)
        self.tools.register("release_lock", self._tool_release_lock)

    def process(self, input_data: Any, context: AgentContext) -> AgentResult:
        if not isinstance(input_data, dict):
            return AgentResult(success=False, errors=["Input must be a dict"])

        action = input_data.get("action", "")

        if action == "coordinate_task":
            return self._coordinate_task(input_data, context)
        elif action == "create_handoff":
            return self._create_handoff(input_data, context)
        elif action == "accept_handoff":
            return self._accept_handoff(input_data, context)
        elif action == "resolve_conflict":
            return self._resolve_conflict(input_data, context)
        elif action == "acquire_lock":
            return self._acquire_lock(input_data, context)
        elif action == "release_lock":
            return self._release_lock(input_data, context)
        else:
            return AgentResult(success=False, errors=[f"Unknown action: {action}"])

    def _coordinate_task(self, data: dict[str, Any], context: AgentContext) -> AgentResult:
        resource_type = data.get("resource_type", "document")
        resource_id = data.get("resource_id", "")
        data.get("assignees", [])

        conflicts = self.conflict_detector.detect_write_write_conflict(
            resource_type, resource_id, "", "", "coordinator", "coordinator",
        )

        schedule = self.scheduler.schedule_handoff(
            from_tz=data.get("from_tz", "UTC"),
            to_tz=data.get("to_tz", "UTC"),
        )

        return AgentResult(
            success=True,
            output={
                "conflicts_detected": conflicts is not None,
                "collaboration_mode": schedule.mode.value,
                "schedule_message": schedule.message,
            },
            metrics={
                "has_conflicts": 1.0 if conflicts else 0.0,
            },
        )

    def _create_handoff(self, data: dict[str, Any], context: AgentContext) -> AgentResult:
        pkg = HandoffPackage(
            task_id=data.get("task_id", ""),
            from_agent_or_user=data.get("from", ""),
            from_region=data.get("from_region", ""),
            from_timezone=data.get("from_tz", "UTC"),
            to_agent_or_user=data.get("to", ""),
            to_region=data.get("to_region", ""),
            to_timezone=data.get("to_tz", "UTC"),
            artifacts=data.get("artifacts", {}),
            context_snapshot=data.get("context_snapshot", {}),
            open_questions=data.get("open_questions", []),
            assumptions=data.get("assumptions", []),
            decisions_made=data.get("decisions_made", []),
        )

        self.handoff_mgr.create_handoff(pkg)

        self.notifier.send_to_channels(
            recipient=pkg.to_agent_or_user,
            channels=[NotificationChannel.IN_APP],
            subject=f"New handoff: {pkg.task_id}",
            body=f"From {pkg.from_agent_or_user} ({pkg.from_region})",
        )

        return AgentResult(
            success=True,
            output={"handoff_id": pkg.id, "status": pkg.status.value},
            metrics={"handoff_created": 1.0},
        )

    def _accept_handoff(self, data: dict[str, Any], context: AgentContext) -> AgentResult:
        handoff_id = data.get("handoff_id", "")
        accepted_by = data.get("accepted_by", "")
        feedback = data.get("feedback", "")

        result = self.handoff_mgr.accept_handoff(handoff_id, accepted_by, feedback)
        if not result:
            return AgentResult(success=False, errors=["Handoff not found or not in pending state"])

        return AgentResult(
            success=True,
            output={"handoff_id": handoff_id, "status": result.status.value},
        )

    def _resolve_conflict(self, data: dict[str, Any], context: AgentContext) -> AgentResult:
        conflict = Conflict(
            conflict_type=ConflictType(data.get("conflict_type", "write_write")),
            resource_type=data.get("resource_type", ""),
            resource_id=data.get("resource_id", ""),
            their_holder=data.get("their_holder", ""),
            our_holder=data.get("our_holder", ""),
        )

        resolution = self.conflict_detector.resolve(conflict)

        return AgentResult(
            success=True,
            output={
                "strategy": resolution.strategy.value,
                "action": resolution.action,
                "notification": resolution.notification,
            },
        )

    def _acquire_lock(self, data: dict[str, Any], context: AgentContext) -> AgentResult:
        result = self.lock_mgr.acquire_lock(
            resource_type=data.get("resource_type", "document"),
            resource_id=data.get("resource_id", ""),
            requester=data.get("requester", ""),
            mode=LockMode(data.get("mode", "exclusive")),
        )

        return AgentResult(
            success=result.success,
            output={
                "lock_id": result.lock_id,
                "success": result.success,
                "conflict_with": result.conflict_with,
            },
            errors=[f"Lock conflict with {result.conflict_with}"] if not result.success else [],
        )

    def _release_lock(self, data: dict[str, Any], context: AgentContext) -> AgentResult:
        lock_id = data.get("lock_id", "")
        requester = data.get("requester", "")
        released = self.lock_mgr.release_lock(lock_id, requester)

        return AgentResult(
            success=released,
            output={"lock_id": lock_id, "released": released},
            errors=["Failed to release lock"] if not released else [],
        )

    def _tool_check_availability(self, agent_or_user: str = "", **kwargs: Any) -> dict[str, Any]:
        return {"available": True, "agent": agent_or_user}

    def _tool_schedule_handoff(
        self,
        from_tz: str = "UTC",
        to_tz: str = "UTC",
        **kwargs: Any,
    ) -> dict[str, Any]:
        result = self.scheduler.schedule_handoff(from_tz, to_tz)
        return {"mode": result.mode.value, "message": result.message}

    def _tool_detect_conflicts(
        self,
        resource_type: str = "",
        resource_id: str = "",
        **kwargs: Any,
    ) -> dict[str, Any]:
        return {
            "conflicts": False,
            "resource": f"{resource_type}:{resource_id}",
        }

    def _tool_create_handoff(self, **kwargs: Any) -> dict[str, Any]:
        return {"handoff_id": "mock-handoff-id"}

    def _tool_acquire_lock(
        self,
        resource_type: str = "",
        resource_id: str = "",
        requester: str = "",
        **kwargs: Any,
    ) -> dict[str, Any]:
        result = self.lock_mgr.acquire_lock(
            resource_type, resource_id, requester,
        )
        return {"success": result.success, "lock_id": result.lock_id}

    def _tool_release_lock(
        self,
        lock_id: str = "",
        requester: str = "",
        **kwargs: Any,
    ) -> dict[str, Any]:
        released = self.lock_mgr.release_lock(lock_id, requester)
        return {"released": released}
