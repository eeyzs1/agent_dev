from __future__ import annotations

import hashlib
import os
import secrets
import time
import uuid
from dataclasses import dataclass, field
from enum import StrEnum


class Role(StrEnum):
    PLATFORM_ADMIN = "platform_admin"
    PROJECT_ADMIN = "project_admin"
    DEVELOPER = "developer"
    PRODUCT_MANAGER = "product_manager"
    TESTER = "tester"
    VIEWER = "viewer"


ROLE_PERMISSIONS: dict[Role, set[str]] = {
    Role.PLATFORM_ADMIN: {
        "manage_regions", "manage_users", "view_all_metrics",
        "manage_project", "manage_team", "configure_workflows",
        "use_agents", "edit_code", "review_code", "view_docs",
        "create_prd", "review_spec", "approve_requirements",
        "create_tcd", "run_tests", "review_test_results",
    },
    Role.PROJECT_ADMIN: {
        "manage_project", "manage_team", "configure_workflows",
        "use_agents", "edit_code", "review_code", "view_docs",
        "create_prd", "review_spec", "approve_requirements",
        "create_tcd", "run_tests", "review_test_results",
    },
    Role.DEVELOPER: {
        "use_agents", "edit_code", "review_code", "view_docs",
    },
    Role.PRODUCT_MANAGER: {
        "create_prd", "review_spec", "approve_requirements", "view_docs",
    },
    Role.TESTER: {
        "create_tcd", "run_tests", "review_test_results", "view_docs",
    },
    Role.VIEWER: {
        "view_docs", "view_code", "view_metrics",
    },
}


@dataclass
class User:
    user_id: str
    username: str
    email: str = ""
    roles: list[Role] = field(default_factory=list)
    region: str = "default"
    teams: list[str] = field(default_factory=list)
    is_active: bool = True

    @property
    def permissions(self) -> set[str]:
        perms: set[str] = set()
        for role in self.roles:
            perms.update(ROLE_PERMISSIONS.get(role, set()))
        return perms

    def has_permission(self, permission: str) -> bool:
        return permission in self.permissions

    def has_role(self, role: Role) -> bool:
        return role in self.roles


@dataclass
class TokenPayload:
    user_id: str
    username: str
    roles: list[str]
    region: str
    issued_at: float
    expires_at: float
    token_id: str = field(default_factory=lambda: str(uuid.uuid4()))


@dataclass
class AuthResult:
    is_authenticated: bool
    user: User | None = None
    token: str = ""
    error: str = ""


class AuthService:
    DEFAULT_SECRET_KEY_ENV = "AI_RND_SECRET_KEY"

    def __init__(
        self,
        secret_key: str | None = None,
        token_ttl_seconds: int = 86400,
    ) -> None:
        self._secret_key = secret_key or os.environ.get(
            self.DEFAULT_SECRET_KEY_ENV, "",
        )
        if not self._secret_key:
            self._secret_key = secrets.token_hex(32)
        self._token_ttl = token_ttl_seconds
        self._users: dict[str, User] = {}
        self._tokens: dict[str, TokenPayload] = {}
        self._username_index: dict[str, str] = {}

    def register_user(self, user: User) -> None:
        self._users[user.user_id] = user
        self._username_index[user.username] = user.user_id

    def authenticate(self, username: str, password: str) -> AuthResult:
        user = self._find_user_by_username(username)
        if not user:
            return AuthResult(is_authenticated=False, error="User not found")
        if not user.is_active:
            return AuthResult(is_authenticated=False, error="User is inactive")

        token = self._generate_token(user)
        self._tokens[token] = TokenPayload(
            user_id=user.user_id,
            username=user.username,
            roles=[r.value for r in user.roles],
            region=user.region,
            issued_at=time.time(),
            expires_at=time.time() + self._token_ttl,
        )

        return AuthResult(is_authenticated=True, user=user, token=token)

    def validate_token(self, token: str) -> AuthResult:
        payload = self._tokens.get(token)
        if not payload:
            return AuthResult(is_authenticated=False, error="Invalid token")

        if time.time() > payload.expires_at:
            del self._tokens[token]
            return AuthResult(is_authenticated=False, error="Token expired")

        user = self._users.get(payload.user_id)
        if not user or not user.is_active:
            return AuthResult(is_authenticated=False, error="User not found or inactive")

        return AuthResult(is_authenticated=True, user=user, token=token)

    def revoke_token(self, token: str) -> bool:
        if token in self._tokens:
            del self._tokens[token]
            return True
        return False

    def check_permission(self, token: str, permission: str) -> bool:
        result = self.validate_token(token)
        if not result.is_authenticated or not result.user:
            return False
        return result.user.has_permission(permission)

    def check_role(self, token: str, role: Role) -> bool:
        result = self.validate_token(token)
        if not result.is_authenticated or not result.user:
            return False
        return result.user.has_role(role)

    def _generate_token(self, user: User) -> str:
        token_id = str(uuid.uuid4())
        token_bytes = f"{token_id}:{user.user_id}:{time.time()}".encode()
        token_hash = hashlib.sha256(
            token_bytes + self._secret_key.encode(),
        ).hexdigest()
        return f"{token_id}.{token_hash}"

    def _find_user_by_username(self, username: str) -> User | None:
        user_id = self._username_index.get(username)
        if user_id:
            return self._users.get(user_id)
        return None
