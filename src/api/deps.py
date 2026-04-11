from __future__ import annotations

from functools import lru_cache

from src.metrics.alerting import AlertManager, HealthChecker
from src.metrics.collector import MetricsCollector, get_default_collector
from src.metrics.engine import MetricsEngine


@lru_cache(maxsize=1)
def get_collector() -> MetricsCollector:
    return get_default_collector()


@lru_cache(maxsize=1)
def get_engine() -> MetricsEngine:
    return MetricsEngine(get_collector())


@lru_cache(maxsize=1)
def get_alert_manager() -> AlertManager:
    return AlertManager(get_engine())


@lru_cache(maxsize=1)
def get_health_checker() -> HealthChecker:
    return HealthChecker(get_collector())
