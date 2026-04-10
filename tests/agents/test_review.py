from __future__ import annotations

import pytest

from src.agents.base import AgentContext, AgentResult, AgentStatus
from src.agents.review import (
    CORRECTNESS_PATTERNS,
    PERFORMANCE_PATTERNS,
    SECURITY_PATTERNS,
    SEVERITY_SCORES,
    CodeReviewAgent,
    ReviewIssue,
    ReviewResult,
)


class TestCodeReviewCore:
    def test_review_with_diff(self):
        agent = CodeReviewAgent()
        diff = """
def login(username, password):
    if password == "admin123":
        return True
    return False
"""
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        output = result.output
        assert isinstance(output, ReviewResult)
        assert len(output.issues) > 0

    def test_review_with_files(self):
        agent = CodeReviewAgent()
        files = [
            {"path": "auth.py", "content": "api_key = 'sk-1234567890'\npassword = 'hardcoded'"},
        ]
        result = agent.run({"files": files}, AgentContext())
        assert result.success
        assert len(result.output.issues) > 0

    def test_review_with_no_input(self):
        agent = CodeReviewAgent()
        result = agent.run({}, AgentContext())
        assert not result.success
        assert "No code diff or files provided" in result.errors[0]


class TestSecurityReview:
    def test_detect_hardcoded_password(self):
        agent = CodeReviewAgent()
        diff = 'password = "my_secret_password"'
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        security_issues = [i for i in result.output.issues if i.dimension == "security"]
        assert len(security_issues) > 0
        assert any(i.severity == "critical" for i in security_issues)

    def test_detect_hardcoded_secret(self):
        agent = CodeReviewAgent()
        diff = 'secret = "my_api_secret_key"'
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        security_issues = [i for i in result.output.issues if i.dimension == "security"]
        assert len(security_issues) > 0

    def test_detect_hardcoded_api_key(self):
        agent = CodeReviewAgent()
        diff = 'api_key = "sk-abcdef123456"'
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        security_issues = [i for i in result.output.issues if i.dimension == "security"]
        assert len(security_issues) > 0

    def test_detect_sql_injection(self):
        agent = CodeReviewAgent()
        diff = "query = 'SELECT * FROM users WHERE id = ' + user_id"
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        security_issues = [i for i in result.output.issues if i.dimension == "security"]
        assert any("SQL injection" in i.message for i in security_issues)

    def test_detect_eval_usage(self):
        agent = CodeReviewAgent()
        diff = "result = eval(user_input)"
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        security_issues = [i for i in result.output.issues if i.dimension == "security"]
        assert any("eval()" in i.message for i in security_issues)

    def test_detect_exec_usage(self):
        agent = CodeReviewAgent()
        diff = "exec(compiled_code)"
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        security_issues = [i for i in result.output.issues if i.dimension == "security"]
        assert any("exec()" in i.message for i in security_issues)

    def test_detect_subprocess(self):
        agent = CodeReviewAgent()
        diff = "subprocess.run(cmd, shell=True)"
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        security_issues = [i for i in result.output.issues if i.dimension == "security"]
        assert any("Subprocess" in i.message for i in security_issues)


class TestCorrectnessReview:
    def test_detect_todo(self):
        agent = CodeReviewAgent()
        diff = "# TODO: implement error handling"
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        correctness_issues = [i for i in result.output.issues if i.dimension == "correctness"]
        assert any("TODO" in i.message for i in correctness_issues)

    def test_detect_fixme(self):
        agent = CodeReviewAgent()
        diff = "# FIXME: this is broken"
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        correctness_issues = [i for i in result.output.issues if i.dimension == "correctness"]
        assert any("FIXME" in i.message for i in correctness_issues)

    def test_detect_bare_except(self):
        agent = CodeReviewAgent()
        diff = "try:\n    pass\nexcept:\n    pass"
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        correctness_issues = [i for i in result.output.issues if i.dimension == "correctness"]
        assert any("Bare except" in i.message for i in correctness_issues)

    def test_detect_pass_statement(self):
        agent = CodeReviewAgent()
        diff = "def placeholder():\n    pass"
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        correctness_issues = [i for i in result.output.issues if i.dimension == "correctness"]
        assert any("pass" in i.message.lower() or "Empty" in i.message for i in correctness_issues)


class TestPerformanceReview:
    def test_detect_n_plus_one_query(self):
        agent = CodeReviewAgent()
        diff = "for item in items: result = db.query('SELECT * FROM x')"
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        perf_issues = [i for i in result.output.issues if i.dimension == "performance"]
        assert len(perf_issues) > 0

    def test_detect_load_all(self):
        agent = CodeReviewAgent()
        diff = "all_records = Model.objects.all()"
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        perf_issues = [i for i in result.output.issues if i.dimension == "performance"]
        assert any("all" in i.message.lower() for i in perf_issues)


class TestMaintainabilityReview:
    def test_detect_long_lines(self):
        agent = CodeReviewAgent()
        long_line = "x = " + "a" * 150
        diff = long_line
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        maintain_issues = [i for i in result.output.issues if i.dimension == "maintainability"]
        assert any("too long" in i.message.lower() for i in maintain_issues)

    def test_detect_large_diff(self):
        agent = CodeReviewAgent()
        diff = "\n".join([f"line {i}" for i in range(600)])
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        maintain_issues = [i for i in result.output.issues if i.dimension == "maintainability"]
        assert any("Large diff" in i.message for i in maintain_issues)


class TestQualityScore:
    def test_quality_score_range(self):
        agent = CodeReviewAgent()
        diff = "def clean_function():\n    return True"
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        assert 0.0 <= result.output.quality_score <= 10.0

    def test_critical_issues_lower_score(self):
        agent = CodeReviewAgent()
        clean_diff = "def clean():\n    return 42"
        dirty_diff = 'password = "admin"\neval(user_input)'
        clean_result = agent.run({"diff": clean_diff}, AgentContext())
        dirty_result = agent.run({"diff": dirty_diff}, AgentContext())
        assert clean_result.output.quality_score >= dirty_result.output.quality_score

    def test_dimension_scores(self):
        agent = CodeReviewAgent()
        diff = 'password = "hardcoded"'
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        scores = result.output.dimension_scores
        assert "security" in scores
        assert "correctness" in scores
        assert "performance" in scores
        assert "maintainability" in scores

    def test_quality_score_metric(self):
        agent = CodeReviewAgent()
        result = agent.run({"diff": "x = 1"}, AgentContext())
        assert result.success
        assert "quality_score" in result.metrics


class TestReviewSummary:
    def test_summary_contains_quality_score(self):
        agent = CodeReviewAgent()
        result = agent.run({"diff": "x = 1"}, AgentContext())
        assert result.success
        assert "Quality Score" in result.output.summary

    def test_summary_with_critical_issues(self):
        agent = CodeReviewAgent()
        diff = 'password = "admin"\neval(input)'
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        if any(i.severity == "critical" for i in result.output.issues):
            assert "critical" in result.output.summary.lower()

    def test_summary_no_issues(self):
        agent = CodeReviewAgent()
        diff = "x = 1 + 2"
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        if not result.output.issues:
            assert "No issues" in result.output.summary


class TestReviewMetrics:
    def test_issue_count_metric(self):
        agent = CodeReviewAgent()
        result = agent.run({"diff": 'password = "x"'}, AgentContext())
        assert result.success
        assert "issue_count" in result.metrics

    def test_severity_breakdown_metrics(self):
        agent = CodeReviewAgent()
        diff = 'password = "admin"\n# TODO: fix\nx = 1'
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        assert "critical_count" in result.metrics
        assert "major_count" in result.metrics
        assert "minor_count" in result.metrics

    def test_severity_counts_match_issues(self):
        agent = CodeReviewAgent()
        diff = 'password = "admin"\n# TODO: fix'
        result = agent.run({"diff": diff}, AgentContext())
        assert result.success
        issues = result.output.issues
        assert result.metrics["critical_count"] == float(sum(1 for i in issues if i.severity == "critical"))
        assert result.metrics["major_count"] == float(sum(1 for i in issues if i.severity == "major"))
        assert result.metrics["minor_count"] == float(sum(1 for i in issues if i.severity == "minor"))


class TestReviewAgentStatus:
    def test_agent_status_after_run(self):
        agent = CodeReviewAgent()
        result = agent.run({"diff": "x = 1"}, AgentContext())
        assert agent.status == AgentStatus.COMPLETED
        assert result.status == AgentStatus.COMPLETED

    def test_agent_status_on_error(self):
        agent = CodeReviewAgent()
        result = agent.run({}, AgentContext())
        assert agent.status == AgentStatus.FAILED
