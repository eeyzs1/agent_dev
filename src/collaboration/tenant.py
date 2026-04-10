from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class TenantIsolationLevel(str, Enum):
    PROJECT = "project"
    TEAM = "team"
    REGION = "region"


@dataclass
class Tenant:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = ""
    isolation_level: TenantIsolationLevel = TenantIsolationLevel.PROJECT
    region: str = "default"
    data_residency_rules: dict[str, str] = field(default_factory=dict)
    allowed_regions: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


class TenantManager:
    def __init__(self) -> None:
        self._tenants: dict[str, Tenant] = {}
        self._resource_tenants: dict[str, str] = {}

    def create_tenant(self, tenant: Tenant) -> Tenant:
        self._tenants[tenant.id] = tenant
        return tenant

    def get_tenant(self, tenant_id: str) -> Optional[Tenant]:
        return self._tenants.get(tenant_id)

    def assign_resource(self, resource_type: str, resource_id: str, tenant_id: str) -> None:
        key = f"{resource_type}:{resource_id}"
        self._resource_tenants[key] = tenant_id

    def get_resource_tenant(self, resource_type: str, resource_id: str) -> Optional[str]:
        key = f"{resource_type}:{resource_id}"
        return self._resource_tenants.get(key)

    def check_access(
        self,
        user_tenant_id: str,
        resource_type: str,
        resource_id: str,
    ) -> bool:
        resource_tenant_id = self.get_resource_tenant(resource_type, resource_id)
        if not resource_tenant_id:
            return True

        if user_tenant_id == resource_tenant_id:
            return True

        user_tenant = self._tenants.get(user_tenant_id)
        if not user_tenant:
            return False

        if user_tenant.isolation_level == TenantIsolationLevel.REGION:
            resource_tenant = self._tenants.get(resource_tenant_id)
            if resource_tenant and resource_tenant.region == user_tenant.region:
                return True

        return False

    def check_data_residency(
        self,
        tenant_id: str,
        target_region: str,
    ) -> bool:
        tenant = self._tenants.get(tenant_id)
        if not tenant:
            return False

        if not tenant.data_residency_rules:
            return True

        for rule_region, policy in tenant.data_residency_rules.items():
            if rule_region == target_region:
                return "allow" in policy.lower() or "store" in policy.lower()

        if tenant.allowed_regions and target_region not in tenant.allowed_regions:
            return False

        return True

    def list_tenants(self, region: str = "") -> list[Tenant]:
        tenants = list(self._tenants.values())
        if region:
            tenants = [t for t in tenants if t.region == region]
        return tenants
