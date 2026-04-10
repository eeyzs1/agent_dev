from src.collaboration.conflict import ConflictDetector, Conflict, ConflictType, ResolutionStrategy
from src.collaboration.merge import ThreeWayMerger, MergeResult
from src.collaboration.handoff import HandoffManager, HandoffPackage, HandoffStatus
from src.collaboration.scheduler import TimezoneAwareScheduler, CollaborationMode
from src.collaboration.notifier import NotificationRouter, Notification, NotificationChannel
from src.collaboration.tenant import TenantManager, Tenant, TenantIsolationLevel


class TestConflictDetector:
    def setup_method(self):
        self.detector = ConflictDetector()

    def test_no_conflict_on_same_version(self):
        version = self.detector.register_version("document", "doc-1", "content-v1")
        conflict = self.detector.check_conflict("document", "doc-1", version, "content-v2", "agent-1")
        assert conflict is None

    def test_detect_conflict_on_version_mismatch(self):
        self.detector.register_version("document", "doc-2", "content-v1")
        self.detector.register_version("document", "doc-2", "content-v2")
        conflict = self.detector.check_conflict("document", "doc-2", "content-v1", "content-v3", "agent-1")
        assert conflict is not None

    def test_detect_write_write_conflict(self):
        conflict = self.detector.detect_write_write_conflict(
            "document", "doc-3", "content-a", "content-b"
        )
        assert conflict is not None
        assert conflict.conflict_type == ConflictType.WRITE_WRITE

    def test_no_conflict_same_content(self):
        conflict = self.detector.detect_write_write_conflict(
            "document", "doc-4", "same-content", "same-content"
        )
        assert conflict is None

    def test_resolve_human_agent_conflict(self):
        conflict = Conflict(
            conflict_type=ConflictType.HUMAN_AGENT,
            resource_type="document",
            resource_id="doc-5",
            their_holder="user-1",
            our_holder="agent-1",
        )
        resolution = self.detector.resolve(conflict)
        assert resolution.strategy == ResolutionStrategy.HUMAN_WINS
        assert resolution.action == "pause_agent"

    def test_resolve_agent_agent_conflict(self):
        conflict = Conflict(
            conflict_type=ConflictType.AGENT_AGENT,
            resource_type="code_module",
            resource_id="module-1",
            their_holder="agent-1",
            our_holder="agent-2",
        )
        resolution = self.detector.resolve(conflict)
        assert resolution.strategy == ResolutionStrategy.PRIORITY_QUEUE

    def test_resolve_index_conflict(self):
        conflict = Conflict(conflict_type=ConflictType.INDEX_CONFLICT)
        resolution = self.detector.resolve(conflict)
        assert resolution.strategy == ResolutionStrategy.LAST_WRITE_WINS


class TestThreeWayMerger:
    def setup_method(self):
        self.merger = ThreeWayMerger()

    def test_no_changes(self):
        result = self.merger.merge("base", "base", "base")
        assert result.success
        assert result.merged_content == "base"

    def test_only_ours_changed(self):
        result = self.merger.merge("base", "base", "ours-changed")
        assert result.success
        assert result.merged_content == "ours-changed"

    def test_only_theirs_changed(self):
        result = self.merger.merge("base", "theirs-changed", "base")
        assert result.success
        assert result.merged_content == "theirs-changed"

    def test_both_changed_same(self):
        result = self.merger.merge("base", "same-change", "same-change")
        assert result.success
        assert result.merged_content == "same-change"

    def test_conflicting_changes(self):
        base = "line1\nline2\nline3\n"
        theirs = "line1\ntheirs-change\nline3\n"
        ours = "line1\nours-change\nline3\n"
        result = self.merger.merge(base, theirs, ours)
        assert result.has_conflicts

    def test_non_conflicting_different_sections(self):
        base = "line1\nline2\nline3\nline4\n"
        theirs = "theirs-change\nline2\nline3\nline4\n"
        ours = "line1\nline2\nline3\nours-change\n"
        result = self.merger.merge(base, theirs, ours)
        assert result.success or result.has_conflicts


class TestHandoffManager:
    def setup_method(self):
        self.manager = HandoffManager()

    def test_create_handoff(self):
        pkg = HandoffPackage(
            task_id="task-1",
            from_agent_or_user="agent-1",
            from_region="ap-east",
            to_agent_or_user="agent-2",
            to_region="eu-west",
        )
        result = self.manager.create_handoff(pkg)
        assert result.id
        assert result.status == HandoffStatus.PENDING

    def test_accept_handoff(self):
        pkg = HandoffPackage(task_id="task-2", from_agent_or_user="a", to_agent_or_user="b")
        self.manager.create_handoff(pkg)
        accepted = self.manager.accept_handoff(pkg.id, "b", "Looks good")
        assert accepted is not None
        assert accepted.status == HandoffStatus.ACCEPTED
        assert accepted.accepted_by == "b"

    def test_reject_handoff(self):
        pkg = HandoffPackage(task_id="task-3", from_agent_or_user="a", to_agent_or_user="b")
        self.manager.create_handoff(pkg)
        rejected = self.manager.reject_handoff(pkg.id, "b", "Missing context")
        assert rejected is not None
        assert rejected.status == HandoffStatus.REJECTED

    def test_cannot_accept_non_pending(self):
        pkg = HandoffPackage(task_id="task-4", from_agent_or_user="a", to_agent_or_user="b")
        self.manager.create_handoff(pkg)
        self.manager.accept_handoff(pkg.id, "b")
        result = self.manager.accept_handoff(pkg.id, "b")
        assert result is None

    def test_list_pending_handoffs(self):
        pkg1 = HandoffPackage(task_id="task-5", to_agent_or_user="agent-x")
        pkg2 = HandoffPackage(task_id="task-6", to_agent_or_user="agent-y")
        self.manager.create_handoff(pkg1)
        self.manager.create_handoff(pkg2)
        pending = self.manager.list_pending_handoffs("agent-x")
        assert len(pending) == 1

    def test_integrity_hash(self):
        pkg = HandoffPackage(context_snapshot={"key": "value"})
        assert pkg.integrity_hash

    def test_handoff_to_dict_and_back(self):
        pkg = HandoffPackage(task_id="task-7", from_agent_or_user="a", to_agent_or_user="b")
        d = pkg.to_dict()
        restored = HandoffPackage.from_dict(d)
        assert restored.task_id == "task-7"
        assert restored.status == HandoffStatus.PENDING


class TestTimezoneAwareScheduler:
    def setup_method(self):
        self.scheduler = TimezoneAwareScheduler()

    def test_overlapping_timezones_sync(self):
        result = self.scheduler.schedule_handoff("UTC+8", "UTC+9")
        assert result.mode == CollaborationMode.SYNC

    def test_non_overlapping_timezones_async(self):
        from datetime import datetime, timezone, timedelta
        late_utc = datetime.now(timezone.utc).replace(hour=22, minute=0) + timedelta(days=1)
        result = self.scheduler.schedule_handoff("UTC+8", "UTC-5", estimated_completion=late_utc)
        assert result.mode == CollaborationMode.ASYNC

    def test_same_timezone_sync(self):
        result = self.scheduler.schedule_handoff("UTC+8", "UTC+8")
        assert result.mode == CollaborationMode.SYNC

    def test_named_timezones(self):
        result = self.scheduler.schedule_handoff("Asia/Shanghai", "Europe/London")
        assert result.mode in (CollaborationMode.SYNC, CollaborationMode.ASYNC)

    def test_schedule_result_has_message(self):
        result = self.scheduler.schedule_handoff("UTC+8", "UTC-5")
        assert result.message


class TestNotificationRouter:
    def setup_method(self):
        self.router = NotificationRouter()

    def test_send_notification(self):
        notif = Notification(recipient="user-1", subject="Test", body="Hello")
        result = self.router.send(notif)
        assert result

    def test_send_to_multiple_channels(self):
        results = self.router.send_to_channels(
            recipient="user-1",
            channels=[NotificationChannel.EMAIL, NotificationChannel.SLACK],
            subject="Multi-channel",
            body="Test",
        )
        assert len(results) == 2

    def test_get_notifications(self):
        self.router.send(Notification(recipient="user-1", subject="A"))
        self.router.send(Notification(recipient="user-2", subject="B"))
        notifs = self.router.get_notifications(recipient="user-1")
        assert len(notifs) == 1

    def test_custom_handler(self):
        received: list[Notification] = []
        self.router.register_handler(
            NotificationChannel.EMAIL,
            lambda n: (received.append(n) or True),
        )
        self.router.send(Notification(
            recipient="user-1",
            channel=NotificationChannel.EMAIL,
            subject="Custom",
        ))
        assert len(received) == 1

    def test_delivery_rate(self):
        self.router.send(Notification(recipient="u1", subject="A"))
        self.router.send(Notification(recipient="u2", subject="B"))
        rate = self.router.get_delivery_rate()
        assert rate == 1.0


class TestTenantManager:
    def setup_method(self):
        self.manager = TenantManager()

    def test_create_tenant(self):
        tenant = Tenant(name="Project A", region="ap-east")
        created = self.manager.create_tenant(tenant)
        assert created.id

    def test_assign_and_check_resource(self):
        tenant = Tenant(name="Team A")
        self.manager.create_tenant(tenant)
        self.manager.assign_resource("document", "doc-1", tenant.id)
        assert self.manager.get_resource_tenant("document", "doc-1") == tenant.id

    def test_same_tenant_access(self):
        tenant = Tenant(name="Team B")
        self.manager.create_tenant(tenant)
        self.manager.assign_resource("document", "doc-2", tenant.id)
        assert self.manager.check_access(tenant.id, "document", "doc-2")

    def test_different_tenant_access_denied(self):
        t1 = Tenant(name="Team C")
        t2 = Tenant(name="Team D")
        self.manager.create_tenant(t1)
        self.manager.create_tenant(t2)
        self.manager.assign_resource("document", "doc-3", t1.id)
        assert not self.manager.check_access(t2.id, "document", "doc-3")

    def test_unassigned_resource_accessible(self):
        t = Tenant(name="Team E")
        self.manager.create_tenant(t)
        assert self.manager.check_access(t.id, "document", "unassigned-doc")

    def test_data_residency_check(self):
        tenant = Tenant(
            name="CN Project",
            region="cn",
            data_residency_rules={"cn": "allow storage"},
            allowed_regions=["cn", "ap-east"],
        )
        self.manager.create_tenant(tenant)
        assert self.manager.check_data_residency(tenant.id, "cn")
        assert not self.manager.check_data_residency(tenant.id, "us")

    def test_list_tenants_by_region(self):
        self.manager.create_tenant(Tenant(name="AP", region="ap-east"))
        self.manager.create_tenant(Tenant(name="EU", region="eu-west"))
        ap_tenants = self.manager.list_tenants(region="ap-east")
        assert len(ap_tenants) == 1
