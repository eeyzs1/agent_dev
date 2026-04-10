from src.infra.model_router import (
    ModelRouter,
    TaskType,
    DataSensitivity,
    DeploymentMode,
    RoutingDecision,
)


class TestModelRouter:
    def setup_method(self):
        self.router = ModelRouter()

    def test_route_requirement_analysis_low_sensitivity(self):
        decision = self.router.route(TaskType.REQUIREMENT_ANALYSIS, DataSensitivity.LOW)
        assert decision.model == "claude-3.5-sonnet"
        assert decision.deployment == DeploymentMode.CLOUD

    def test_route_code_generation_high_sensitivity(self):
        decision = self.router.route(TaskType.CODE_GENERATION, DataSensitivity.HIGH)
        assert decision.model == "deepseek-coder-v2"
        assert decision.deployment == DeploymentMode.PRIVATE

    def test_route_general_qa_low_sensitivity(self):
        decision = self.router.route(TaskType.GENERAL_QA, DataSensitivity.LOW)
        assert decision.model == "qwen2.5-72b"
        assert decision.deployment == DeploymentMode.PRIVATE

    def test_route_with_preferred_region(self):
        decision = self.router.route(
            TaskType.REQUIREMENT_ANALYSIS,
            DataSensitivity.LOW,
            preferred_region="eu-west-1",
        )
        assert decision.region == "eu-west-1"

    def test_route_private_model_always_local(self):
        decision = self.router.route(TaskType.CODE_GENERATION, DataSensitivity.HIGH)
        assert decision.region == "local"

    def test_route_require_tools(self):
        decision = self.router.route(
            TaskType.GENERAL_QA,
            DataSensitivity.LOW,
            require_tools=True,
        )
        model_config = self.router.models.get(decision.model)
        assert model_config is not None
        assert model_config.supports_tools

    def test_route_latency_estimate(self):
        private_decision = self.router.route(TaskType.CODE_GENERATION, DataSensitivity.HIGH)
        assert private_decision.latency_estimate_ms == 50.0

        cloud_decision = self.router.route(TaskType.REQUIREMENT_ANALYSIS, DataSensitivity.LOW)
        assert cloud_decision.latency_estimate_ms > 0

    def test_all_task_types_have_rules(self):
        for task_type in TaskType:
            for sensitivity in DataSensitivity:
                decision = self.router.route(task_type, sensitivity)
                assert decision.model
                assert decision.provider
                assert decision.deployment in (DeploymentMode.PRIVATE, DeploymentMode.CLOUD)

    def test_routing_decision_has_reason(self):
        decision = self.router.route(TaskType.CODE_REVIEW, DataSensitivity.MEDIUM)
        assert "code_review" in decision.reason
        assert "medium" in decision.reason
