from __future__ import annotations

import pytest

from src.agents.base import AgentContext, AgentResult, AgentStatus
from src.agents.testgen import (
    E2E_TEST_TEMPLATE,
    INTEGRATION_TEST_TEMPLATE,
    UNIT_TEST_TEMPLATE,
    CoverageReport,
    TestFile,
    TestGenerationAgent,
    TestOutput,
    TestRunResult,
)


class TestTestGenerationCore:
    def test_generate_from_spec_and_code(self):
        agent = TestGenerationAgent()
        result = agent.run(
            {
                "spec": [{"id": "REQ-1", "title": "Feature"}],
                "code_output": {
                    "files": [
                        {"path": "models/user.py", "description": "User Model"},
                    ],
                },
                "language": "python",
            },
            AgentContext(),
        )
        assert result.success
        output = result.output
        assert isinstance(output, TestOutput)
        assert len(output.test_files) > 0

    def test_generate_default_component_when_no_code(self):
        agent = TestGenerationAgent()
        result = agent.run(
            {"spec": [{"id": "REQ-1"}], "language": "python"},
            AgentContext(),
        )
        assert result.success
        assert len(result.output.test_files) > 0

    def test_invalid_input_type(self):
        agent = TestGenerationAgent()
        result = agent.run("invalid", AgentContext())
        assert not result.success
        assert "Input must be a dict" in result.errors[0]


class TestTestTypeGeneration:
    def test_unit_tests_generated(self):
        agent = TestGenerationAgent()
        result = agent.run(
            {
                "spec": [{"id": "REQ-1"}],
                "code_output": {"files": [{"path": "user.py", "description": "User"}]},
                "language": "python",
            },
            AgentContext(),
        )
        assert result.success
        unit_files = [f for f in result.output.test_files if f.test_type == "unit"]
        assert len(unit_files) > 0

    def test_integration_tests_generated(self):
        agent = TestGenerationAgent()
        result = agent.run(
            {
                "spec": [{"id": "REQ-1"}],
                "code_output": {"files": [{"path": "user.py", "description": "User"}]},
                "language": "python",
            },
            AgentContext(),
        )
        assert result.success
        integration_files = [f for f in result.output.test_files if f.test_type == "integration"]
        assert len(integration_files) > 0

    def test_e2e_tests_generated(self):
        agent = TestGenerationAgent()
        result = agent.run(
            {
                "spec": [{"id": "REQ-1"}],
                "code_output": {"files": [{"path": "user.py", "description": "User"}]},
                "language": "python",
            },
            AgentContext(),
        )
        assert result.success
        e2e_files = [f for f in result.output.test_files if f.test_type == "e2e"]
        assert len(e2e_files) > 0

    def test_three_test_types_per_component(self):
        agent = TestGenerationAgent()
        result = agent.run(
            {
                "spec": [{"id": "REQ-1"}],
                "code_output": {"files": [{"path": "user.py", "description": "User"}]},
                "language": "python",
            },
            AgentContext(),
        )
        assert result.success
        types = {f.test_type for f in result.output.test_files}
        assert "unit" in types
        assert "integration" in types
        assert "e2e" in types


class TestCoverageReport:
    def test_coverage_report_included(self):
        agent = TestGenerationAgent()
        result = agent.run(
            {
                "spec": [{"id": "REQ-1"}],
                "code_output": {"files": [{"path": "user.py", "description": "User"}]},
            },
            AgentContext(),
        )
        assert result.success
        coverage = result.output.coverage
        assert isinstance(coverage, CoverageReport)
        assert 0.0 <= coverage.line_coverage <= 1.0
        assert 0.0 <= coverage.branch_coverage <= 1.0
        assert 0.0 <= coverage.function_coverage <= 1.0


class TestTestFileStructure:
    def test_unit_test_file_path(self):
        agent = TestGenerationAgent()
        result = agent.run(
            {
                "spec": [{"id": "REQ-1"}],
                "code_output": {"files": [{"path": "user.py", "description": "User"}]},
                "language": "python",
            },
            AgentContext(),
        )
        assert result.success
        unit_files = [f for f in result.output.test_files if f.test_type == "unit"]
        assert all("tests/unit/" in f.path for f in unit_files)

    def test_integration_test_file_path(self):
        agent = TestGenerationAgent()
        result = agent.run(
            {
                "spec": [{"id": "REQ-1"}],
                "code_output": {"files": [{"path": "user.py", "description": "User"}]},
                "language": "python",
            },
            AgentContext(),
        )
        assert result.success
        int_files = [f for f in result.output.test_files if f.test_type == "integration"]
        assert all("tests/integration/" in f.path for f in int_files)

    def test_e2e_test_file_path(self):
        agent = TestGenerationAgent()
        result = agent.run(
            {
                "spec": [{"id": "REQ-1"}],
                "code_output": {"files": [{"path": "user.py", "description": "User"}]},
                "language": "python",
            },
            AgentContext(),
        )
        assert result.success
        e2e_files = [f for f in result.output.test_files if f.test_type == "e2e"]
        assert all("tests/e2e/" in f.path for f in e2e_files)

    def test_test_case_count(self):
        agent = TestGenerationAgent()
        result = agent.run(
            {
                "spec": [{"id": "REQ-1"}],
                "code_output": {"files": [{"path": "user.py", "description": "User"}]},
                "language": "python",
            },
            AgentContext(),
        )
        assert result.success
        total_cases = sum(f.case_count for f in result.output.test_files)
        assert total_cases > 0


class TestTestGenerationMetrics:
    def test_test_file_count_metric(self):
        agent = TestGenerationAgent()
        result = agent.run(
            {
                "spec": [{"id": "REQ-1"}],
                "code_output": {"files": [{"path": "user.py", "description": "User"}]},
            },
            AgentContext(),
        )
        assert result.success
        assert "test_file_count" in result.metrics
        assert result.metrics["test_file_count"] > 0

    def test_total_test_cases_metric(self):
        agent = TestGenerationAgent()
        result = agent.run(
            {
                "spec": [{"id": "REQ-1"}],
                "code_output": {"files": [{"path": "user.py", "description": "User"}]},
            },
            AgentContext(),
        )
        assert result.success
        assert "total_test_cases" in result.metrics
        assert result.metrics["total_test_cases"] > 0

    def test_coverage_metrics(self):
        agent = TestGenerationAgent()
        result = agent.run(
            {
                "spec": [{"id": "REQ-1"}],
                "code_output": {"files": [{"path": "user.py", "description": "User"}]},
            },
            AgentContext(),
        )
        assert result.success
        assert "line_coverage" in result.metrics
        assert "branch_coverage" in result.metrics


class TestTestGenerationTools:
    def test_default_tools_registered(self):
        agent = TestGenerationAgent()
        tools = agent.tools.list_tools()
        assert "search_test_patterns" in tools
        assert "analyze_coverage" in tools
        assert "read_document" in tools

    def test_search_test_patterns_tool(self):
        agent = TestGenerationAgent()
        result = agent.tools.execute("search_test_patterns", query="crud test")
        assert isinstance(result, list)

    def test_analyze_coverage_tool(self):
        agent = TestGenerationAgent()
        result = agent.tools.execute("analyze_coverage", source_path="src/")
        assert isinstance(result, dict)
        assert "line_coverage" in result


class TestMultipleComponents:
    def test_multiple_components_generate_multiple_test_suites(self):
        agent = TestGenerationAgent()
        result = agent.run(
            {
                "spec": [{"id": "REQ-1"}, {"id": "REQ-2"}],
                "code_output": {
                    "files": [
                        {"path": "user.py", "description": "User Model"},
                        {"path": "order.py", "description": "Order Model"},
                    ],
                },
                "language": "python",
            },
            AgentContext(),
        )
        assert result.success
        assert len(result.output.test_files) >= 6

    def test_summary_includes_total_count(self):
        agent = TestGenerationAgent()
        result = agent.run(
            {
                "spec": [{"id": "REQ-1"}],
                "code_output": {"files": [{"path": "user.py", "description": "User"}]},
            },
            AgentContext(),
        )
        assert result.success
        assert "test files" in result.output.summary.lower() or "test cases" in result.output.summary.lower()
