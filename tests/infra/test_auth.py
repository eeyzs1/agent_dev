from src.infra.auth import AuthService, User, Role, ROLE_PERMISSIONS


class TestUser:
    def test_user_permissions(self):
        user = User(user_id="u1", username="dev", roles=[Role.DEVELOPER])
        assert user.has_permission("use_agents")
        assert user.has_permission("edit_code")
        assert not user.has_permission("manage_users")

    def test_user_multiple_roles(self):
        user = User(
            user_id="u2",
            username="lead",
            roles=[Role.DEVELOPER, Role.PROJECT_ADMIN],
        )
        assert user.has_permission("use_agents")
        assert user.has_permission("manage_project")

    def test_platform_admin_has_all_permissions(self):
        user = User(user_id="u3", username="admin", roles=[Role.PLATFORM_ADMIN])
        for perm in ROLE_PERMISSIONS[Role.PLATFORM_ADMIN]:
            assert user.has_permission(perm)

    def test_viewer_permissions(self):
        user = User(user_id="u4", username="viewer", roles=[Role.VIEWER])
        assert user.has_permission("view_docs")
        assert not user.has_permission("edit_code")


class TestAuthService:
    def setup_method(self):
        self.auth = AuthService(secret_key="test-secret-key")
        self.user = User(
            user_id="u1",
            username="testuser",
            email="test@example.com",
            roles=[Role.DEVELOPER],
            region="ap-east",
        )
        self.auth.register_user(self.user)

    def test_authenticate_success(self):
        result = self.auth.authenticate("testuser", "any_password")
        assert result.is_authenticated
        assert result.user is not None
        assert result.token

    def test_authenticate_unknown_user(self):
        result = self.auth.authenticate("unknown", "password")
        assert not result.is_authenticated

    def test_validate_token(self):
        auth_result = self.auth.authenticate("testuser", "pass")
        validation = self.auth.validate_token(auth_result.token)
        assert validation.is_authenticated
        assert validation.user is not None
        assert validation.user.username == "testuser"

    def test_validate_invalid_token(self):
        result = self.auth.validate_token("invalid-token")
        assert not result.is_authenticated

    def test_revoke_token(self):
        auth_result = self.auth.authenticate("testuser", "pass")
        revoked = self.auth.revoke_token(auth_result.token)
        assert revoked
        validation = self.auth.validate_token(auth_result.token)
        assert not validation.is_authenticated

    def test_check_permission(self):
        auth_result = self.auth.authenticate("testuser", "pass")
        assert self.auth.check_permission(auth_result.token, "use_agents")
        assert not self.auth.check_permission(auth_result.token, "manage_users")

    def test_check_role(self):
        auth_result = self.auth.authenticate("testuser", "pass")
        assert self.auth.check_role(auth_result.token, Role.DEVELOPER)
        assert not self.auth.check_role(auth_result.token, Role.PLATFORM_ADMIN)

    def test_inactive_user_cannot_authenticate(self):
        inactive_user = User(
            user_id="u2",
            username="inactive",
            roles=[Role.DEVELOPER],
            is_active=False,
        )
        self.auth.register_user(inactive_user)
        result = self.auth.authenticate("inactive", "pass")
        assert not result.is_authenticated
