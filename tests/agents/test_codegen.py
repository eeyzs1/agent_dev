from __future__ import annotations

import pytest

from src.agents.base import AgentContext, AgentResult, AgentStatus
from src.agents.codegen import (
    CODE_TEMPLATES,
    LANGUAGE_MAP,
    CodeFile,
    CodeGenerationAgent,
    CodeOutput,
    CompilationResult,
)
from src.uds.models import (
    Architecture,
    Component,
    TDDDocument,
    TDDMetadata,
)


def _make_tdd(
    components: list[Component] | None = None,
    tech_stack: str = "python",
) -> TDDDocument:
    return TDDDocument(
        metadata=TDDMetadata(id="TDD-test-001", title="Test TDD", author="tester"),
        architecture=Architecture(
            pattern="microservice",
            components=components or [
                Component(
                    name="UserService",
                    responsibility="User management",
                    tech_stack=tech_stack,
                ),
            ],
        ),
    )


class TestCodeGenerationCore:
    def test_generate_from_tdd(self):
        agent = CodeGenerationAgent()
        tdd = _make_tdd()
        result = agent.run({"tdd": tdd}, AgentContext())
        assert result.success
        output = result.output
        assert isinstance(output, CodeOutput)
        assert len(output.files) > 0
        assert output.language == "python"

    def test_generate_from_requirements_only(self):
        agent = CodeGenerationAgent()
        result = agent.run(
            {"requirements": [{"id": "REQ-1", "title": "Feature"}]},
            AgentContext(),
        )
        assert result.success
        assert len(result.output.files) > 0

    def test_no_input_returns_error(self):
        agent = CodeGenerationAgent()
        result = agent.run({}, AgentContext())
        assert not result.success
        assert "No TDD or requirements provided" in result.errors[0]


class TestMultiLanguageSupport:
    @pytest.mark.parametrize("tech_keyword,expected_lang", [
        ("python", "python"),
        ("fastapi", "python"),
        ("django", "python"),
        ("java", "java"),
        ("spring", "java"),
        ("typescript", "typescript"),
        ("react", "typescript"),
        ("go", "go"),
    ])
    def test_language_detection(self, tech_keyword: str, expected_lang: str):
        agent = CodeGenerationAgent()
        tdd = _make_tdd(tech_stack=tech_keyword)
        result = agent.run({"tdd": tdd}, AgentContext())
        assert result.success
        assert result.output.language == expected_lang

    def test_python_template_generation(self):
        agent = CodeGenerationAgent()
        tdd = _make_tdd(tech_stack="python")
        result = agent.run({"tdd": tdd}, AgentContext())
        assert result.success
        output = result.output
        model_files = [f for f in output.files if "model" in f.path]
        api_files = [f for f in output.files if "api" in f.path or "route" in f.path]
        assert len(model_files) > 0
        assert len(api_files) > 0

    def test_typescript_template_generation(self):
        agent = CodeGenerationAgent()
        tdd = _make_tdd(tech_stack="typescript")
        result = agent.run({"tdd": tdd}, AgentContext())
        assert result.success
        output = result.output
        assert any(".ts" in f.path for f in output.files)

    def test_java_template_generation(self):
        agent = CodeGenerationAgent()
        tdd = _make_tdd(tech_stack="java")
        result = agent.run({"tdd": tdd}, AgentContext())
        assert result.success
        output = result.output
        assert any("Controller" in f.description or "class" in f.content for f in output.files)

    def test_unknown_language_defaults_to_python(self):
        agent = CodeGenerationAgent()
        tdd = _make_tdd(tech_stack="unknown_lang")
        result = agent.run({"tdd": tdd}, AgentContext())
        assert result.success
        assert result.output.language == "python"


class TestCodeOutputStructure:
    def test_output_contains_model_and_api(self):
        agent = CodeGenerationAgent()
        tdd = _make_tdd()
        result = agent.run({"tdd": tdd}, AgentContext())
        assert result.success
        output = result.output
        assert len(output.files) >= 2
        assert output.compilation_result is not None
        assert output.compilation_result.success

    def test_test_files_generated(self):
        agent = CodeGenerationAgent()
        tdd = _make_tdd()
        result = agent.run({"tdd": tdd}, AgentContext())
        assert result.success
        assert len(result.output.test_files) > 0

    def test_output_summary(self):
        agent = CodeGenerationAgent()
        tdd = _make_tdd()
        result = agent.run({"tdd": tdd}, AgentContext())
        assert result.success
        assert result.output.summary != ""

    def test_multiple_components(self):
        agent = CodeGenerationAgent()
        tdd = _make_tdd(components=[
            Component(name="UserService", responsibility="Users", tech_stack="python"),
            Component(name="OrderService", responsibility="Orders", tech_stack="python"),
        ])
        result = agent.run({"tdd": tdd}, AgentContext())
        assert result.success
        assert len(result.output.files) >= 4
        assert result.metrics["component_count"] == 2.0


class TestCodeGenerationMetrics:
    def test_file_count_metric(self):
        agent = CodeGenerationAgent()
        tdd = _make_tdd()
        result = agent.run({"tdd": tdd}, AgentContext())
        assert result.success
        assert "file_count" in result.metrics
        assert result.metrics["file_count"] > 0

    def test_test_file_count_metric(self):
        agent = CodeGenerationAgent()
        tdd = _make_tdd()
        result = agent.run({"tdd": tdd}, AgentContext())
        assert result.success
        assert "test_file_count" in result.metrics
        assert result.metrics["test_file_count"] > 0

    def test_component_count_metric(self):
        agent = CodeGenerationAgent()
        tdd = _make_tdd()
        result = agent.run({"tdd": tdd}, AgentContext())
        assert result.success
        assert "component_count" in result.metrics


class TestCodeGenerationNamingConventions:
    def test_class_name_conversion(self):
        agent = CodeGenerationAgent()
        assert agent._to_class_name("user service") == "UserService"
        assert agent._to_class_name("order-management") == "OrderManagement"
        assert agent._to_class_name("API Gateway") == "ApiGateway"

    def test_resource_name_conversion(self):
        agent = CodeGenerationAgent()
        assert agent._to_resource_name("user service") == "user_service"
        assert agent._to_resource_name("order-management") == "order_management"

    def test_field_generation(self):
        agent = CodeGenerationAgent()
        fields = agent._generate_fields([{"name": "email", "type": "str"}])
        assert "email" in fields
        assert "str" in fields

    def test_empty_fields(self):
        agent = CodeGenerationAgent()
        assert agent._generate_fields([]) == ""


class TestCodeGenerationTools:
    def test_default_tools_registered(self):
        agent = CodeGenerationAgent()
        tools = agent.tools.list_tools()
        assert "search_codebase" in tools
        assert "check_concurrent_edits" in tools
        assert "read_document" in tools

    def test_search_codebase_tool(self):
        agent = CodeGenerationAgent()
        result = agent.tools.execute("search_codebase", query="user model")
        assert isinstance(result, list)

    def test_check_concurrent_edits_tool(self):
        agent = CodeGenerationAgent()
        result = agent.tools.execute("check_concurrent_edits", files=["models/user.py"])
        assert isinstance(result, list)


class TestCodeGenerationWithLanguageOverride:
    def test_explicit_language_override(self):
        agent = CodeGenerationAgent()
        result = agent.run(
            {"requirements": [{"id": "REQ-1"}], "language": "typescript"},
            AgentContext(),
        )
        assert result.success
        assert result.output.language == "typescript"

    def test_tdd_language_takes_precedence(self):
        agent = CodeGenerationAgent()
        tdd = _make_tdd(tech_stack="java")
        result = agent.run({"tdd": tdd, "language": "python"}, AgentContext())
        assert result.success
        assert result.output.language == "java"
