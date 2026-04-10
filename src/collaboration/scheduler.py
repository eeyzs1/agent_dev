from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Optional


class CollaborationMode(str, Enum):
    SYNC = "sync"
    ASYNC = "async"
    HYBRID = "hybrid"


@dataclass
class ScheduleResult:
    mode: CollaborationMode
    window: Optional[tuple[datetime, datetime]] = None
    handoff_time: Optional[datetime] = None
    message: str = ""


class TimezoneAwareScheduler:
    DEFAULT_WORKING_HOURS = (9, 18)

    def schedule_handoff(
        self,
        from_tz: str,
        to_tz: str,
        estimated_completion: Optional[datetime] = None,
    ) -> ScheduleResult:
        from_offset = self._parse_utc_offset(from_tz)
        to_offset = self._parse_utc_offset(to_tz)

        now = datetime.now(timezone.utc)
        ref_time = estimated_completion or now

        from_working = self._get_working_hours_utc(ref_time, from_offset)
        to_working = self._get_working_hours_utc(ref_time, to_offset)

        overlap = self._find_overlap(from_working, to_working)

        if overlap:
            return ScheduleResult(
                mode=CollaborationMode.SYNC,
                window=overlap,
                message="Working hours overlap detected, sync collaboration recommended",
            )

        next_available = self._next_working_start(ref_time, to_offset)
        return ScheduleResult(
            mode=CollaborationMode.ASYNC,
            handoff_time=next_available,
            message=f"No working hours overlap, async handoff scheduled for {to_tz} working hours",
        )

    def _parse_utc_offset(self, tz_str: str) -> float:
        if tz_str == "UTC":
            return 0.0
        if tz_str.startswith("UTC"):
            rest = tz_str[3:]
            if not rest:
                return 0.0
            try:
                return float(rest)
            except ValueError:
                return 0.0
        offset_map = {
            "Asia/Shanghai": 8.0,
            "Asia/Tokyo": 9.0,
            "Asia/Singapore": 8.0,
            "Europe/London": 0.0,
            "Europe/Berlin": 1.0,
            "Europe/Paris": 1.0,
            "America/New_York": -5.0,
            "America/Los_Angeles": -8.0,
            "America/Chicago": -6.0,
        }
        return offset_map.get(tz_str, 0.0)

    def _get_working_hours_utc(
        self, ref_date: datetime, utc_offset: float
    ) -> tuple[datetime, datetime]:
        start_hour, end_hour = self.DEFAULT_WORKING_HOURS

        local_date = ref_date.replace(tzinfo=None) + timedelta(hours=utc_offset)
        day_start = local_date.replace(hour=start_hour, minute=0, second=0, microsecond=0)
        day_end = local_date.replace(hour=end_hour, minute=0, second=0, microsecond=0)

        utc_start = day_start - timedelta(hours=utc_offset)
        utc_end = day_end - timedelta(hours=utc_offset)

        return (utc_start, utc_end)

    def _find_overlap(
        self,
        hours_a: tuple[datetime, datetime],
        hours_b: tuple[datetime, datetime],
    ) -> Optional[tuple[datetime, datetime]]:
        start = max(hours_a[0], hours_b[0])
        end = min(hours_a[1], hours_b[1])
        if start < end:
            return (start, end)
        return None

    def _next_working_start(self, after: datetime, utc_offset: float) -> datetime:
        start_hour, _ = self.DEFAULT_WORKING_HOURS
        local_time = after + timedelta(hours=utc_offset)

        next_start = local_time.replace(
            hour=start_hour, minute=0, second=0, microsecond=0
        )
        if local_time >= next_start:
            next_start += timedelta(days=1)

        return next_start - timedelta(hours=utc_offset)
