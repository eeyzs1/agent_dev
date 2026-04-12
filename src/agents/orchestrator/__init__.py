from __future__ import annotations

import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from src.agents.base import AgentContext, AgentResult, BaseAgent, ToolRegistry
from src.infra.model_router import TaskType

logger = logging.getLogger(__name__)


ORCHESTRATOR_SYSTEM_PROMPT = """You are an AI R&D orchestrator. Given a user request, you plan and execute a development workflow.

Available tools:
- adapt_document: Convert external format (markdown/confluence/jira/office) to UDS
- analyze_requirements: Analyze a PRD document for ambiguities, feasibility, and task breakdown
- generate_code: Generate code from requirements and/or technical design
- generate_tests: Generate test cases from requirements and code
- review_code: Review code for security, correctness, performance, and maintainability
- validate_document: Validate a UDS document against the schema

Your workflow:
1. If input is raw text (not UDS), first call adapt_document to convert it
2. Then analyze_requirements to understand the document
3. Based on the request, call the appropriate tools in sequence
4. For a full pipeline: analyze → generate_code → generate_tests → review_code
5. Return a structured summary of all results

Respond in JSON:
{
  "plan": [{"tool": "...", "input_key": "...", "description": "..."}],
  "reasoning": "Why this plan"
}"""

ORCHESTRATOR_DECISION_PROMPT = """Given the current state, decide the next action.

Completed steps: {completed}
Remaining plan: {remaining}
Current context keys: {context_keys}

If all planned steps are done, respond: {{"done": true, "summary": "..."}}
Otherwise respond: {{"done": false, "next_tool": "...", "input_from": "key in context"}}"""


@dataclass
class PipelineStep:
    tool_name: str
    input_key: str
    output_key: str
    description: str = ""
    status: str = "pending"
    result: Any = None
    duration_seconds: float = 0.0
    llm_used: bool = False


@dataclass
class PipelineResult:
    request_id: str = ""
    status: str = "pending"
    steps: list[PipelineStep] = field(default_factory=list)
    context: dict[str, Any] = field(default_factory=dict)
    summary: str = ""
    total_duration_seconds: float = 0.0
    llm_used: bool = False
    token_usage: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "status": self.status,
            "steps": [
                {
                    "tool": s.tool_name,
                    "output_key": s.output_key,
                    "status": s.status,
                    "duration_seconds": round(s.duration_seconds, 3),
                    "llm_used": s.llm_used,
                }
                for s in self.steps
            ],
            "context_keys": list(self.context.keys()),
            "summary": self.summary,
            "total_duration_seconds": round(self.total_duration_seconds, 3),
            "llm_used": self.llm_used,
        }


class OrchestratorAgent(BaseAgent):
    agent_type = "orchestrator"
    description = "Intelligent R&D orchestrator that plans and executes development workflows"
    system_prompt = ORCHESTRATOR_SYSTEM_PROMPT
    task_type = TaskType.WORKFLOW_ORCHESTRATION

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
        self._register_pipeline_tools()

    def _register_pipeline_tools(self) -> None:
        self.tools.register("adapt_document", self._tool_adapt_document)
        self.tools.register("analyze_requirements", self._tool_analyze_requirements)
        self.tools.register("generate_code", self._tool_generate_code)
        self.tools.register("generate_tests", self._tool_generate_tests)
        self.tools.register("review_code", self._tool_review_code)
        self.tools.register("validate_document", self._tool_validate_document)

    def process(self, input_data: Any, context: AgentContext) -> AgentResult:
        started_at = time.time()
        request_id = f"pipe-{uuid.uuid4().hex[:8]}"

        if not isinstance(input_data, dict):
            return AgentResult(success=False, errors=["Input must be a dict"])

        pipeline = PipelineResult(request_id=request_id)

        plan = self._create_plan(input_data)
        pipeline.steps = plan

        any_llm_used = False
        total_tokens: dict[str, int] = {}

        for step in pipeline.steps:
            step_input = self._resolve_step_input(step, pipeline.context, input_data)
            step_started = time.time()

            try:
                result = self.tools.execute(step.tool_name, **step_input)
                step.result = result
                step.status = "completed"
                step.output_key = f"{step.tool_name}_result"
                pipeline.context[step.output_key] = result

                if isinstance(result, dict):
                    step.llm_used = result.get("llm_used", False)
                    if step.llm_used:
                        any_llm_used = True
                    tu = result.get("token_usage", {})
                    for k, v in tu.items() if isinstance(tu, dict) else []:
                        total_tokens[k] = total_tokens.get(k, 0) + v

            except Exception as e:
                step.status = "failed"
                step.result = {"error": str(e)}
                logger.error("Pipeline step %s failed: %s", step.tool_name, str(e)[:200])

            step.duration_seconds = time.time() - step_started

        pipeline.status = "completed" if all(s.status == "completed" for s in pipeline.steps) else "partial"
        pipeline.total_duration_seconds = time.time() - started_at
        pipeline.llm_used = any_llm_used
        pipeline.token_usage = total_tokens
        pipeline.summary = self._generate_summary(pipeline)

        return AgentResult(
            success=pipeline.status in ("completed", "partial"),
            output=pipeline,
            token_usage=total_tokens,
            llm_used=any_llm_used,
            metrics={
                "step_count": float(len(pipeline.steps)),
                "completed_steps": float(sum(1 for s in pipeline.steps if s.status == "completed")),
                "total_duration": pipeline.total_duration_seconds,
                "llm_used": float(any_llm_used),
            },
        )

    def _create_plan(self, input_data: dict[str, Any]) -> list[PipelineStep]:
        llm_result, token_usage, llm_used = self._try_llm_plan(input_data)

        if llm_used and llm_result and llm_result.get("plan"):
            steps = []
            for i, item in enumerate(llm_result["plan"][:10]):
                if isinstance(item, dict):
                    steps.append(PipelineStep(
                        tool_name=item.get("tool", ""),
                        input_key=item.get("input_key", ""),
                        output_key=f"step_{i}",
                        description=item.get("description", ""),
                    ))
            if steps:
                return steps

        return self._default_plan(input_data)

    def _try_llm_plan(self, input_data: dict[str, Any]) -> tuple[dict[str, Any], dict[str, int], bool]:
        has_raw_content = bool(input_data.get("content"))
        has_prd = input_data.get("document_type") == "PRD" or "requirements" in input_data
        has_code = bool(input_data.get("code") or input_data.get("diff"))
        pipeline_type = input_data.get("pipeline", "full")

        prompt = f"Plan a development pipeline for this request:\n"
        prompt += f"- Has raw content to adapt: {has_raw_content}\n"
        prompt += f"- Has PRD/requirements: {has_prd}\n"
        prompt += f"- Has code to review: {has_code}\n"
        prompt += f"- Pipeline type: {pipeline_type}\n"

        result, tokens, llm_used = self._llm_chat_json(prompt, temperature=0.2)
        return result, tokens, llm_used

    def _default_plan(self, input_data: dict[str, Any]) -> list[PipelineStep]:
        steps: list[PipelineStep] = []
        has_raw_content = bool(input_data.get("content"))
        has_prd = input_data.get("document_type") == "PRD" or "requirements" in input_data
        pipeline_type = input_data.get("pipeline", "full")

        if has_raw_content:
            steps.append(PipelineStep(
                tool_name="adapt_document",
                input_key="content",
                output_key="adapt_result",
                description="Convert raw content to UDS",
            ))

        if has_prd or has_raw_content:
            steps.append(PipelineStep(
                tool_name="analyze_requirements",
                input_key="prd",
                output_key="analysis_result",
                description="Analyze requirements for ambiguities and feasibility",
            ))

        if pipeline_type in ("code_gen", "full"):
            steps.append(PipelineStep(
                tool_name="generate_code",
                input_key="analysis_result",
                output_key="code_result",
                description="Generate code from requirements",
            ))

        if pipeline_type in ("code_gen", "full"):
            steps.append(PipelineStep(
                tool_name="generate_tests",
                input_key="code_result",
                output_key="test_result",
                description="Generate tests for the code",
            ))

        if pipeline_type == "full":
            steps.append(PipelineStep(
                tool_name="review_code",
                input_key="code_result",
                output_key="review_result",
                description="Review generated code",
            ))

        return steps

    def _resolve_step_input(
        self, step: PipelineStep, context: dict[str, Any], original_input: dict[str, Any],
    ) -> dict[str, Any]:
        if step.input_key in original_input:
            return {"input_data": original_input[step.input_key]}

        if step.input_key in context:
            return {"input_data": context[step.input_key]}

        for key, value in context.items():
            if step.tool_name == "generate_tests" and "code" in key:
                return {"input_data": {"spec": [], "code_output": value}}
            if step.tool_name == "review_code" and "code" in key:
                return {"input_data": {"diff": str(value)}}

        if step.tool_name == "analyze_requirements":
            return {"input_data": original_input}
        if step.tool_name == "adapt_document":
            return {"input_data": original_input}

        return {"input_data": original_input}

    def _generate_summary(self, pipeline: PipelineResult) -> str:
        completed = sum(1 for s in pipeline.steps if s.status == "completed")
        total = len(pipeline.steps)
        parts = [f"Pipeline {pipeline.request_id}: {completed}/{total} steps completed"]

        for step in pipeline.steps:
            status_icon = "✓" if step.status == "completed" else "✗"
            llm_tag = " [LLM]" if step.llm_used else " [规则]"
            parts.append(f"  {status_icon} {step.tool_name}{llm_tag} ({step.duration_seconds:.2f}s)")

        if pipeline.llm_used:
            parts.append(f"LLM增强模式，总耗时 {pipeline.total_duration_seconds:.2f}s")
        else:
            parts.append(f"规则回退模式，总耗时 {pipeline.total_duration_seconds:.2f}s")

        return "\n".join(parts)

    def _tool_adapt_document(self, input_data: Any = None, **kwargs: Any) -> dict[str, Any]:
        from src.adapters.confluence import ConfluenceAdapter
        from src.adapters.jira import JiraAdapter
        from src.adapters.markdown import MarkdownAdapter
        from src.adapters.office import OfficeAdapter

        data = input_data if isinstance(input_data, dict) else {"content": str(input_data)}
        content = data.get("content", "")
        source_format = data.get("source_format", "markdown")

        if not content:
            return {"status": "skipped", "reason": "no content to adapt", "llm_used": False}

        adapters = {
            "markdown": MarkdownAdapter,
            "confluence": ConfluenceAdapter,
            "jira": JiraAdapter,
            "office": OfficeAdapter,
        }
        adapter_cls = adapters.get(source_format, MarkdownAdapter)
        adapter = adapter_cls()

        try:
            uds_doc, validation = adapter.adapt(content)
            return {
                "status": "adapted",
                "document_type": uds_doc.document_type if uds_doc else "unknown",
                "is_valid": validation.is_valid,
                "uds_doc": uds_doc,
                "llm_used": False,
            }
        except Exception as e:
            return {"status": "error", "error": str(e), "llm_used": False}

    def _tool_analyze_requirements(self, input_data: Any = None, **kwargs: Any) -> dict[str, Any]:
        from src.agents.requirement import RequirementAnalysisAgent

        data = input_data if isinstance(input_data, dict) else {}
        agent = RequirementAnalysisAgent(
            llm_client=self.llm_client,
            metrics_collector=self._metrics,
        )
        ctx = AgentContext(region="default")
        result = agent.run(data, ctx)

        output = result.output
        if hasattr(output, "__dataclass_fields__"):
            from dataclasses import asdict
            output = asdict(output)

        return {
            "status": "completed" if result.success else "failed",
            "analysis": output,
            "llm_used": result.llm_used,
            "token_usage": result.token_usage,
            "errors": result.errors,
        }

    def _tool_generate_code(self, input_data: Any = None, **kwargs: Any) -> dict[str, Any]:
        from src.agents.codegen import CodeGenerationAgent

        data = input_data if isinstance(input_data, dict) else {}
        if "analysis" in data and isinstance(data["analysis"], dict):
            req_data = data["analysis"].get("requirements", [])
            data["requirements"] = req_data

        agent = CodeGenerationAgent(
            llm_client=self.llm_client,
            metrics_collector=self._metrics,
        )
        ctx = AgentContext(region="default")
        result = agent.run(data, ctx)

        output = result.output
        if hasattr(output, "__dataclass_fields__"):
            from dataclasses import asdict
            output = asdict(output)

        return {
            "status": "completed" if result.success else "failed",
            "code": output,
            "llm_used": result.llm_used,
            "token_usage": result.token_usage,
            "errors": result.errors,
        }

    def _tool_generate_tests(self, input_data: Any = None, **kwargs: Any) -> dict[str, Any]:
        from src.agents.testgen import TestGenerationAgent

        data = input_data if isinstance(input_data, dict) else {}
        agent = TestGenerationAgent(
            llm_client=self.llm_client,
            metrics_collector=self._metrics,
        )
        ctx = AgentContext(region="default")
        result = agent.run(data, ctx)

        output = result.output
        if hasattr(output, "__dataclass_fields__"):
            from dataclasses import asdict
            output = asdict(output)

        return {
            "status": "completed" if result.success else "failed",
            "tests": output,
            "llm_used": result.llm_used,
            "token_usage": result.token_usage,
            "errors": result.errors,
        }

    def _tool_review_code(self, input_data: Any = None, **kwargs: Any) -> dict[str, Any]:
        from src.agents.review import CodeReviewAgent

        data = input_data if isinstance(input_data, dict) else {}
        agent = CodeReviewAgent(
            llm_client=self.llm_client,
            metrics_collector=self._metrics,
        )
        ctx = AgentContext(region="default")
        result = agent.run(data, ctx)

        output = result.output
        if hasattr(output, "__dataclass_fields__"):
            from dataclasses import asdict
            output = asdict(output)

        return {
            "status": "completed" if result.success else "failed",
            "review": output,
            "llm_used": result.llm_used,
            "token_usage": result.token_usage,
            "errors": result.errors,
        }

    def _tool_validate_document(self, input_data: Any = None, **kwargs: Any) -> dict[str, Any]:
        from src.uds.validator import UDSValidator

        data = input_data if isinstance(input_data, dict) else {}
        validator = UDSValidator()
        result = validator.validate(data)

        return {
            "status": "validated",
            "is_valid": result.is_valid,
            "errors": [e.message for e in result.errors],
            "warnings": [w.message for w in result.warnings],
            "llm_used": False,
        }
