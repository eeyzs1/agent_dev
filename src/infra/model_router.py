from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Optional


class DataSensitivity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class TaskType(str, Enum):
    REQUIREMENT_ANALYSIS = "requirement_analysis"
    TECH_DESIGN = "tech_design"
    CODE_GENERATION = "code_generation"
    TEST_GENERATION = "test_generation"
    CODE_REVIEW = "code_review"
    DOCUMENT_ENHANCEMENT = "document_enhancement"
    GENERAL_QA = "general_qa"


class DeploymentMode(str, Enum):
    PRIVATE = "private"
    CLOUD = "cloud"


@dataclass
class ModelConfig:
    name: str
    provider: str
    deployment: DeploymentMode
    max_tokens: int = 4096
    supports_tools: bool = True
    regions: list[str] | None = None


@dataclass
class RoutingDecision:
    model: str
    provider: str
    deployment: DeploymentMode
    region: str
    reason: str
    latency_estimate_ms: float = 0.0


MODELS: dict[str, ModelConfig] = {
    "claude-3.5-sonnet": ModelConfig(
        name="claude-3.5-sonnet",
        provider="anthropic",
        deployment=DeploymentMode.CLOUD,
        max_tokens=8192,
        supports_tools=True,
        regions=["us-east-1", "eu-west-1", "ap-east-1"],
    ),
    "deepseek-coder-v2": ModelConfig(
        name="deepseek-coder-v2",
        provider="deepseek",
        deployment=DeploymentMode.PRIVATE,
        max_tokens=4096,
        supports_tools=True,
        regions=["local"],
    ),
    "qwen2.5-72b": ModelConfig(
        name="qwen2.5-72b",
        provider="alibaba",
        deployment=DeploymentMode.PRIVATE,
        max_tokens=4096,
        supports_tools=False,
        regions=["local"],
    ),
    "gpt-4o": ModelConfig(
        name="gpt-4o",
        provider="openai",
        deployment=DeploymentMode.CLOUD,
        max_tokens=8192,
        supports_tools=True,
        regions=["us-east-1", "eu-west-1"],
    ),
}


ROUTING_RULES: dict[TaskType, dict[DataSensitivity, str]] = {
    TaskType.REQUIREMENT_ANALYSIS: {
        DataSensitivity.LOW: "claude-3.5-sonnet",
        DataSensitivity.MEDIUM: "claude-3.5-sonnet",
        DataSensitivity.HIGH: "deepseek-coder-v2",
    },
    TaskType.TECH_DESIGN: {
        DataSensitivity.LOW: "claude-3.5-sonnet",
        DataSensitivity.MEDIUM: "claude-3.5-sonnet",
        DataSensitivity.HIGH: "deepseek-coder-v2",
    },
    TaskType.CODE_GENERATION: {
        DataSensitivity.LOW: "claude-3.5-sonnet",
        DataSensitivity.MEDIUM: "deepseek-coder-v2",
        DataSensitivity.HIGH: "deepseek-coder-v2",
    },
    TaskType.TEST_GENERATION: {
        DataSensitivity.LOW: "claude-3.5-sonnet",
        DataSensitivity.MEDIUM: "claude-3.5-sonnet",
        DataSensitivity.HIGH: "deepseek-coder-v2",
    },
    TaskType.CODE_REVIEW: {
        DataSensitivity.LOW: "claude-3.5-sonnet",
        DataSensitivity.MEDIUM: "deepseek-coder-v2",
        DataSensitivity.HIGH: "deepseek-coder-v2",
    },
    TaskType.DOCUMENT_ENHANCEMENT: {
        DataSensitivity.LOW: "qwen2.5-72b",
        DataSensitivity.MEDIUM: "qwen2.5-72b",
        DataSensitivity.HIGH: "qwen2.5-72b",
    },
    TaskType.GENERAL_QA: {
        DataSensitivity.LOW: "qwen2.5-72b",
        DataSensitivity.MEDIUM: "qwen2.5-72b",
        DataSensitivity.HIGH: "deepseek-coder-v2",
    },
}


class ModelRouter:
    def __init__(
        self,
        models: dict[str, ModelConfig] | None = None,
        rules: dict[TaskType, dict[DataSensitivity, str]] | None = None,
        default_region: str = "ap-east-1",
    ) -> None:
        self.models = models or MODELS
        self.rules = rules or ROUTING_RULES
        self.default_region = default_region

    def route(
        self,
        task_type: TaskType,
        data_sensitivity: DataSensitivity = DataSensitivity.MEDIUM,
        preferred_region: str = "",
        require_tools: bool = False,
    ) -> RoutingDecision:
        model_name = self._resolve_model(task_type, data_sensitivity)
        model_config = self.models.get(model_name)

        if not model_name or not model_config:
            fallback = "claude-3.5-sonnet"
            model_config = self.models.get(fallback, ModelConfig(
                name=fallback, provider="anthropic", deployment=DeploymentMode.CLOUD,
            ))
            model_name = fallback

        if require_tools and not model_config.supports_tools:
            alternative = self._find_tool_capable_model(task_type, data_sensitivity)
            if alternative:
                model_name = alternative
                model_config = self.models[alternative]

        region = self._resolve_region(model_config, preferred_region)
        latency = self._estimate_latency(model_config, region)

        return RoutingDecision(
            model=model_name,
            provider=model_config.provider,
            deployment=model_config.deployment,
            region=region,
            reason=f"Task={task_type.value}, Sensitivity={data_sensitivity.value}, "
                   f"Deployment={model_config.deployment.value}",
            latency_estimate_ms=latency,
        )

    def _resolve_model(self, task_type: TaskType, sensitivity: DataSensitivity) -> str:
        task_rules = self.rules.get(task_type)
        if not task_rules:
            return "claude-3.5-sonnet"
        return task_rules.get(sensitivity, "claude-3.5-sonnet")

    def _find_tool_capable_model(
        self, task_type: TaskType, sensitivity: DataSensitivity
    ) -> Optional[str]:
        task_rules = self.rules.get(task_type, {})
        for sens_level in [sensitivity, DataSensitivity.LOW, DataSensitivity.MEDIUM]:
            model_name = task_rules.get(sens_level)
            if model_name and model_name in self.models:
                if self.models[model_name].supports_tools:
                    return model_name
        for name, config in self.models.items():
            if config.supports_tools and config.deployment == DeploymentMode.CLOUD:
                return name
        return None

    def _resolve_region(self, model_config: ModelConfig, preferred: str) -> str:
        if not model_config.regions:
            return self.default_region
        if preferred and preferred in model_config.regions:
            return preferred
        if model_config.deployment == DeploymentMode.PRIVATE:
            return "local"
        return model_config.regions[0] if model_config.regions else self.default_region

    def _estimate_latency(self, model_config: ModelConfig, region: str) -> float:
        if model_config.deployment == DeploymentMode.PRIVATE:
            return 50.0
        if region == self.default_region:
            return 200.0
        return 500.0
