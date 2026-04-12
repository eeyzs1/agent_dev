from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from src.agents.base import AgentContext, AgentResult, BaseAgent, ToolRegistry
from src.infra.model_router import TaskType


@dataclass
class ReviewIssue:
    dimension: str = ""
    severity: str = ""
    file: str = ""
    line: int = 0
    message: str = ""
    suggestion: str = ""


@dataclass
class ReviewResult:
    issues: list[ReviewIssue] = field(default_factory=list)
    quality_score: float = 0.0
    dimension_scores: dict[str, float] = field(default_factory=dict)
    summary: str = ""


SECURITY_PATTERNS: list[dict[str, Any]] = [
    {"pattern": "password", "check": "hardcoded", "severity": "critical", "message": "Possible hardcoded password"},
    {"pattern": "secret", "check": "hardcoded", "severity": "critical", "message": "Possible hardcoded secret"},
    {"pattern": "api_key", "check": "hardcoded", "severity": "critical", "message": "Possible hardcoded API key"},
    {"pattern": "token", "check": "hardcoded", "severity": "major", "message": "Possible hardcoded token"},
    {"pattern": "SELECT.*FROM", "check": "sql_injection", "severity": "critical", "message": "Possible SQL injection vulnerability"},
    {"pattern": "eval\\(", "check": "code_injection", "severity": "critical", "message": "Use of eval() is a security risk"},
    {"pattern": "exec\\(", "check": "code_injection", "severity": "critical", "message": "Use of exec() is a security risk"},
    {"pattern": "subprocess", "check": "command_injection", "severity": "major", "message": "Subprocess call, verify input sanitization"},
]

CORRECTNESS_PATTERNS: list[dict[str, Any]] = [
    {"pattern": "TODO", "severity": "minor", "message": "TODO comment found"},
    {"pattern": "FIXME", "severity": "major", "message": "FIXME comment indicates known issue"},
    {"pattern": "HACK", "severity": "major", "message": "HACK comment indicates workaround"},
    {"pattern": r"^\s*pass\s*$", "severity": "minor", "message": "Empty implementation (pass statement)", "flags": ["MULTILINE"]},
    {"pattern": "except\\s*:", "severity": "major", "message": "Bare except clause, catch specific exceptions"},
    {"pattern": "except Exception", "severity": "minor", "message": "Broad exception catch, consider being more specific"},
]

PERFORMANCE_PATTERNS: list[dict[str, Any]] = [
    {"pattern": "for.*in.*\\.query\\(", "severity": "minor", "message": "Possible N+1 query pattern"},
    {"pattern": "sleep\\(", "severity": "minor", "message": "Hardcoded sleep, consider async approach"},
    {"pattern": "\\.all\\(\\)", "severity": "minor", "message": "Loading all records, consider pagination"},
]

SEVERITY_SCORES: dict[str, float] = {
    "critical": -3.0, "major": -1.5, "minor": -0.5, "info": 0.0,
}

LLM_SYSTEM_PROMPT = """You are an expert code reviewer. Review the provided code for:
1. Security vulnerabilities (injection, hardcoded secrets, auth issues)
2. Correctness (logic errors, edge cases, error handling)
3. Performance (N+1 queries, memory leaks, unnecessary operations)
4. Maintainability (code smell, naming, complexity)
5. Consistency (style, patterns, conventions)

Respond in JSON with this exact structure:
{
  "issues": [{"dimension": "security|correctness|performance|maintainability|consistency", "severity": "critical|major|minor|info", "line": 0, "message": "...", "suggestion": "..."}],
  "quality_score": 0.0,
  "dimension_scores": {"correctness": 0.0, "security": 0.0, "performance": 0.0, "maintainability": 0.0, "consistency": 0.0},
  "summary": "Brief review summary"
}

Score each dimension 0.0-10.0. Quality score is weighted average."""


class CodeReviewAgent(BaseAgent):
    agent_type = "code_review"
    description = "Reviews code for correctness, security, performance, maintainability, and consistency"
    system_prompt = LLM_SYSTEM_PROMPT
    task_type = TaskType.CODE_REVIEW

    review_dimensions = ["correctness", "security", "performance", "maintainability", "consistency"]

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

    def process(self, input_data: Any, context: AgentContext) -> AgentResult:
        if isinstance(input_data, dict):
            diff = input_data.get("diff", "")
            files = input_data.get("files", [])
        else:
            diff = str(input_data) if input_data else ""
            files = []

        if not diff and not files:
            return AgentResult(success=False, errors=["No code diff or files provided for review"])

        code_text = diff
        if isinstance(files, list):
            for f in files:
                if isinstance(f, dict):
                    code_text += "\n" + f.get("content", "")
                elif hasattr(f, "content"):
                    code_text += "\n" + f.content

        llm_result, token_usage, llm_used = self._try_llm_review(code_text)

        if llm_used and llm_result and llm_result.get("issues"):
            result = self._parse_llm_review(llm_result)
        else:
            result = self._rule_based_review(diff, files)
            llm_used = False

        return AgentResult(
            success=True,
            output=result,
            token_usage=token_usage,
            llm_used=llm_used,
            metrics={
                "quality_score": result.quality_score,
                "issue_count": float(len(result.issues)),
                "critical_count": float(sum(1 for i in result.issues if i.severity == "critical")),
                "major_count": float(sum(1 for i in result.issues if i.severity == "major")),
                "minor_count": float(sum(1 for i in result.issues if i.severity == "minor")),
                "llm_used": float(llm_used),
            },
        )

    def _try_llm_review(self, code_text: str) -> tuple[dict[str, Any], dict[str, int], bool]:
        truncated = code_text[:8000] if len(code_text) > 8000 else code_text
        user_msg = f"Review this code and identify all issues:\n\n```\n{truncated}\n```"
        result, token_usage, llm_used = self._llm_chat_json(user_msg, temperature=0.2)
        return result, token_usage, llm_used

    def _parse_llm_review(self, llm_result: dict[str, Any]) -> ReviewResult:
        issues = []
        for item in llm_result.get("issues", [])[:30]:
            if isinstance(item, dict):
                issues.append(ReviewIssue(
                    dimension=item.get("dimension", "correctness"),
                    severity=item.get("severity", "minor"),
                    line=item.get("line", 0),
                    message=item.get("message", ""),
                    suggestion=item.get("suggestion", ""),
                ))

        dim_scores = llm_result.get("dimension_scores", {})
        quality = llm_result.get("quality_score", 0.0)
        try:
            quality = float(quality)
        except (TypeError, ValueError):
            quality = 0.0

        return ReviewResult(
            issues=issues,
            quality_score=round(max(0.0, min(10.0, quality)), 1),
            dimension_scores={k: round(max(0.0, min(10.0, float(v))), 1) for k, v in dim_scores.items() if isinstance(v, (int, float))},
            summary=llm_result.get("summary", ""),
        )

    def _rule_based_review(self, diff: str, files: list[Any]) -> ReviewResult:
        all_issues: list[ReviewIssue] = []
        all_issues.extend(self._review_security(diff, files))
        all_issues.extend(self._review_correctness(diff, files))
        all_issues.extend(self._review_performance(diff, files))
        all_issues.extend(self._review_maintainability(diff, files))
        dimension_scores = self._calculate_dimension_scores(all_issues)
        quality_score = self._calculate_quality_score(dimension_scores)
        return ReviewResult(
            issues=all_issues,
            quality_score=quality_score,
            dimension_scores=dimension_scores,
            summary=self._generate_summary(all_issues, quality_score),
        )

    def _review_security(self, diff: str, files: list[Any]) -> list[ReviewIssue]:
        issues: list[ReviewIssue] = []
        content = diff
        if isinstance(files, list):
            for f in files:
                if isinstance(f, dict):
                    content += "\n" + f.get("content", "")
        for pattern_def in SECURITY_PATTERNS:
            matches = re.finditer(pattern_def["pattern"], content, re.IGNORECASE)
            for match in matches:
                line_num = content[:match.start()].count("\n") + 1
                issues.append(ReviewIssue(dimension="security", severity=pattern_def["severity"], line=line_num, message=pattern_def["message"], suggestion=f"Review and fix {pattern_def['check']} issue"))
        return issues

    def _review_correctness(self, diff: str, files: list[Any]) -> list[ReviewIssue]:
        issues: list[ReviewIssue] = []
        for pattern_def in CORRECTNESS_PATTERNS:
            flags = re.IGNORECASE
            if "flags" in pattern_def:
                for flag_name in pattern_def["flags"]:
                    if flag_name == "MULTILINE":
                        flags |= re.MULTILINE
            matches = re.finditer(pattern_def["pattern"], diff, flags)
            for match in matches:
                line_num = diff[:match.start()].count("\n") + 1
                issues.append(ReviewIssue(dimension="correctness", severity=pattern_def["severity"], line=line_num, message=pattern_def["message"]))
        return issues

    def _review_performance(self, diff: str, files: list[Any]) -> list[ReviewIssue]:
        issues: list[ReviewIssue] = []
        for pattern_def in PERFORMANCE_PATTERNS:
            matches = re.finditer(pattern_def["pattern"], diff, re.IGNORECASE)
            for match in matches:
                line_num = diff[:match.start()].count("\n") + 1
                issues.append(ReviewIssue(dimension="performance", severity=pattern_def["severity"], line=line_num, message=pattern_def["message"]))
        return issues

    def _review_maintainability(self, diff: str, files: list[Any]) -> list[ReviewIssue]:
        issues: list[ReviewIssue] = []
        lines = diff.split("\n")
        for i, line in enumerate(lines, 1):
            stripped = line.strip()
            if len(stripped) > 120:
                issues.append(ReviewIssue(dimension="maintainability", severity="minor", line=i, message=f"Line too long ({len(stripped)} chars)", suggestion="Break into multiple lines"))
        if diff.count("\n") > 500:
            issues.append(ReviewIssue(dimension="maintainability", severity="minor", message="Large diff, consider breaking into smaller changes"))
        return issues

    def _calculate_dimension_scores(self, issues: list[ReviewIssue]) -> dict[str, float]:
        scores: dict[str, float] = {d: 10.0 for d in self.review_dimensions}
        for issue in issues:
            dim = issue.dimension
            if dim in scores:
                penalty = SEVERITY_SCORES.get(issue.severity, 0.0)
                scores[dim] = max(0.0, scores[dim] + penalty)
        return scores

    def _calculate_quality_score(self, dimension_scores: dict[str, float]) -> float:
        if not dimension_scores:
            return 0.0
        weights = {"correctness": 0.3, "security": 0.3, "performance": 0.15, "maintainability": 0.15, "consistency": 0.1}
        total = sum(dimension_scores.get(d, 0.0) * w for d, w in weights.items())
        return round(total, 1)

    def _generate_summary(self, issues: list[ReviewIssue], quality_score: float) -> str:
        critical = sum(1 for i in issues if i.severity == "critical")
        major = sum(1 for i in issues if i.severity == "major")
        minor = sum(1 for i in issues if i.severity == "minor")
        parts = [f"Quality Score: {quality_score}/10"]
        if critical:
            parts.append(f"⚠️ {critical} critical issues must be fixed")
        if major:
            parts.append(f"🔧 {major} major issues should be addressed")
        if minor:
            parts.append(f"💡 {minor} minor suggestions")
        if not issues:
            parts.append("✅ No issues found")
        return " | ".join(parts)
