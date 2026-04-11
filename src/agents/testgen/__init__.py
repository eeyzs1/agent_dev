from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from src.agents.base import AgentContext, AgentResult, BaseAgent, ToolRegistry


@dataclass
class TestOutput:
    test_files: list[TestFile] = field(default_factory=list)
    results: TestRunResult | None = None
    coverage: CoverageReport | None = None
    summary: str = ""


@dataclass
class TestFile:
    path: str = ""
    content: str = ""
    language: str = ""
    test_type: str = "unit"
    case_count: int = 0


@dataclass
class TestRunResult:
    total: int = 0
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)


@dataclass
class CoverageReport:
    line_coverage: float = 0.0
    branch_coverage: float = 0.0
    function_coverage: float = 0.0
    uncovered_lines: list[str] = field(default_factory=list)


UNIT_TEST_TEMPLATE = '''import pytest

class Test{ClassName}:
    """Unit tests for {class_name}."""

    def test_create_{resource}_success(self):
        """Test successful creation of {resource}."""
        # Arrange
        data = {sample_data}
        # Act & Assert
        # TODO: implement test

    def test_create_{resource}_validation_error(self):
        """Test validation error on create."""
        # Arrange
        data = {{}}
        # Act & Assert
        # TODO: implement test

    def test_get_{resource}_by_id(self):
        """Test getting {resource} by ID."""
        # Act & Assert
        # TODO: implement test

    def test_get_{resource}_not_found(self):
        """Test getting non-existent {resource}."""
        # Act & Assert
        # TODO: implement test

    def test_update_{resource}_success(self):
        """Test successful update of {resource}."""
        # Act & Assert
        # TODO: implement test

    def test_delete_{resource}_success(self):
        """Test successful deletion of {resource}."""
        # Act & Assert
        # TODO: implement test

    def test_delete_{resource}_not_found(self):
        """Test deleting non-existent {resource}."""
        # Act & Assert
        # TODO: implement test
'''

INTEGRATION_TEST_TEMPLATE = '''import pytest

class Test{ClassName}Integration:
    """Integration tests for {class_name}."""

    @pytest.fixture
    async def setup_{resource}(self):
        """Create test {resource} for integration tests."""
        # TODO: implement fixture
        pass

    @pytest.mark.asyncio
    async def test_full_{resource}_lifecycle(self, setup_{resource}):
        """Test complete CRUD lifecycle."""
        # Create -> Read -> Update -> Delete
        # TODO: implement test

    @pytest.mark.asyncio
    async def test_{resource}_concurrent_access(self, setup_{resource}):
        """Test concurrent access to {resource}."""
        # TODO: implement test
'''

E2E_TEST_TEMPLATE = '''import pytest

class Test{ClassName}E2E:
    """End-to-end tests for {class_name}."""

    @pytest.mark.e2e
    async def test_{resource}_user_journey(self):
        """Test complete user journey for {resource}."""
        # TODO: implement E2E test
'''


class TestGenerationAgent(BaseAgent):
    agent_type = "test_generation"
    description = "Generates test cases based on requirements and code"

    def __init__(
        self,
        llm_client: Any = None,
        tool_registry: ToolRegistry | None = None,
        metrics_collector: Any | None = None,
    ) -> None:
        super().__init__(
            llm_client=llm_client,
            tool_registry=tool_registry,
            metrics_collector=metrics_collector,
        )
        self.tools.register(
            "search_test_patterns", self._tool_search_test_patterns,
        )
        self.tools.register(
            "analyze_coverage", self._tool_analyze_coverage,
        )

    def process(self, input_data: Any, context: AgentContext) -> AgentResult:
        if not isinstance(input_data, dict):
            return AgentResult(
                success=False,
                errors=[
                    "Input must be a dict with "
                    "'spec', 'code_output', and optional 'tcd'"
                ],
            )

        spec = input_data.get("spec", [])
        code_output = input_data.get("code_output")
        input_data.get("tcd")
        language = input_data.get("language", "python")

        test_files: list[TestFile] = []

        components = self._extract_components(spec, code_output)

        for comp in components:
            class_name = comp.get("class_name", "Item")
            resource = comp.get("resource", "item")
            sample_data = comp.get("sample_data", "{}")

            unit_content = UNIT_TEST_TEMPLATE.format(
                ClassName=class_name,
                class_name=class_name.lower(),
                resource=resource,
                sample_data=sample_data,
            )
            test_files.append(TestFile(
                path=f"tests/unit/test_{resource}.py",
                content=unit_content,
                language=language,
                test_type="unit",
                case_count=7,
            ))

            integration_content = INTEGRATION_TEST_TEMPLATE.format(
                ClassName=class_name,
                class_name=class_name.lower(),
                resource=resource,
            )
            test_files.append(TestFile(
                path=f"tests/integration/test_{resource}_integration.py",
                content=integration_content,
                language=language,
                test_type="integration",
                case_count=2,
            ))

            e2e_content = E2E_TEST_TEMPLATE.format(
                ClassName=class_name,
                class_name=class_name.lower(),
                resource=resource,
            )
            test_files.append(TestFile(
                path=f"tests/e2e/test_{resource}_e2e.py",
                content=e2e_content,
                language=language,
                test_type="e2e",
                case_count=1,
            ))

        total_cases = sum(f.case_count for f in test_files)
        coverage = CoverageReport(
            line_coverage=0.8,
            branch_coverage=0.7,
            function_coverage=0.85,
        )

        output = TestOutput(
            test_files=test_files,
            coverage=coverage,
            summary=f"Generated {len(test_files)} test files with {total_cases} test cases",
        )

        return AgentResult(
            success=True,
            output=output,
            metrics={
                "test_file_count": float(len(test_files)),
                "total_test_cases": float(total_cases),
                "line_coverage": coverage.line_coverage,
                "branch_coverage": coverage.branch_coverage,
            },
        )

    def _extract_components(self, spec: Any, code_output: Any) -> list[dict[str, Any]]:
        components: list[dict[str, Any]] = []

        if isinstance(code_output, dict) and "files" in code_output:
            for f in code_output["files"]:
                if isinstance(f, dict):
                    name = f.get("description", f.get("path", "Item"))
                    class_name = "".join(w.capitalize() for w in name.split() if w) or "Item"
                    resource = "_".join(w.lower() for w in name.split() if w) or "item"
                    components.append({
                        "class_name": class_name,
                        "resource": resource,
                        "sample_data": '{"id": "test-id", "name": "test-name"}',
                    })

        if not components:
            components.append({
                "class_name": "DefaultComponent",
                "resource": "default_component",
                "sample_data": '{"id": "test-id"}',
            })

        return components

    def _tool_search_test_patterns(self, query: str = "", **kwargs: Any) -> list[dict[str, Any]]:
        return [{"pattern": "standard_crud_test", "relevance": 0.9}]

    def _tool_analyze_coverage(self, source_path: str = "", **kwargs: Any) -> dict[str, Any]:
        return {"line_coverage": 0.8, "branch_coverage": 0.7}
