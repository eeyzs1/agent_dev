from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

logger = logging.getLogger(__name__)


class NotificationChannel(StrEnum):
    EMAIL = "email"
    SLACK = "slack"
    TEAMS = "teams"
    FEISHU = "feishu"
    WEBHOOK = "webhook"
    IN_APP = "in_app"


@dataclass
class Notification:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    recipient: str = ""
    channel: NotificationChannel = NotificationChannel.IN_APP
    subject: str = ""
    body: str = ""
    priority: str = "normal"
    created_at: float = field(default_factory=time.time)
    delivered: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


class NotificationRouter:
    def __init__(self) -> None:
        self._handlers: dict[NotificationChannel, Callable[[Notification], bool]] = {}
        self._notifications: list[Notification] = []

    def register_handler(
        self, channel: NotificationChannel, handler: Callable[[Notification], bool]
    ) -> None:
        self._handlers[channel] = handler

    def send(self, notification: Notification) -> bool:
        self._notifications.append(notification)

        handler = self._handlers.get(notification.channel)
        if handler:
            try:
                result = handler(notification)
                notification.delivered = result
                return result
            except Exception:
                logger.exception(
                    "Notification handler failed for channel %s",
                    notification.channel.value,
                )
                notification.delivered = False
                return False

        notification.delivered = True
        return True

    def send_to_channels(
        self,
        recipient: str,
        channels: list[NotificationChannel],
        subject: str,
        body: str,
        priority: str = "normal",
    ) -> list[Notification]:
        results: list[Notification] = []
        for channel in channels:
            notif = Notification(
                recipient=recipient,
                channel=channel,
                subject=subject,
                body=body,
                priority=priority,
            )
            self.send(notif)
            results.append(notif)
        return results

    def get_notifications(
        self,
        recipient: str = "",
        channel: NotificationChannel | None = None,
        delivered: bool | None = None,
        limit: int = 100,
    ) -> list[Notification]:
        result = self._notifications
        if recipient:
            result = [n for n in result if n.recipient == recipient]
        if channel:
            result = [n for n in result if n.channel == channel]
        if delivered is not None:
            result = [n for n in result if n.delivered == delivered]
        return result[-limit:]

    def get_delivery_rate(self) -> float:
        if not self._notifications:
            return 0.0
        delivered = sum(1 for n in self._notifications if n.delivered)
        return delivered / len(self._notifications)
