from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from src.agents.base import AgentContext, AgentResult, BaseAgent, ToolRegistry
from src.infra.model_router import TaskType
from src.uds.models import AcceptanceCriterion, PRDDocument, Requirement, RequirementType


@dataclass
class RequirementSpec:
    requirements: list[Requirement] = field(default_factory=list)
    clarification_questions: list[str] = field(default_factory=list)
    feasibility_assessment: FeasibilityAssessment | None = None
    task_breakdown: list[TaskItem] = field(default_factory=list)
    ambiguities: list[Ambiguity] = field(default_factory=list)


@dataclass
class Ambiguity:
    requirement_id: str = ""
    type: str = ""
    description: str = ""
    suggestion: str = ""


@dataclass
class FeasibilityAssessment:
    overall_score: float = 0.0
    technical_feasibility: float = 0.0
    resource_availability: float = 0.0
    timeline_risk: float = 0.0
    notes: list[str] = field(default_factory=list)


@dataclass
class TaskItem:
    id: str = ""
    title: str = ""
    description: str = ""
    estimated_effort: str = "M"
    dependencies: list[str] = field(default_factory=list)
    assigned_requirement: str = ""


AMBIGUITY_PATTERNS: list[dict[str, str]] = [
    {"pattern": r"(?:应该|需要|可以|shall|should|may|might|could)", "type": "modal_verb", "description": "Modal verb indicates uncertainty"},
    {"pattern": r"(?:等等|etc\.|and so on|…|\.\.\.)", "type": "incomplete_list", "description": "Incomplete list detected"},
    {"pattern": r"(?:适当|合理|足够|proper|reasonable|adequate|appropriate)", "type": "subjective_term", "description": "Subjective term lacks measurable criteria"},
    {"pattern": r"(?:快速|高效|稳定|fast|efficient|stable|performant)", "type": "vague_metric", "description": "Vague performance metric without numbers"},
    {"pattern": r"(?:用户友好|易用|user.?friendly|easy|simple)", "type": "vague_ux", "description": "Vague UX requirement without specifics"},
    {"pattern": r"(?:兼容|支持|compatible|support)(?!.*(?:版本|version|浏览器|browser))", "type": "unspecified_scope", "description": "Compatibility/support without specifying scope"},
    {"pattern": r"(?:安全|secure|safe)(?!.*(?:加密|认证|授权|encrypt|auth))", "type": "vague_security", "description": "Security requirement without specifics"},
]

CLARIFICATION_TEMPLATES: dict[str, str] = {
    "modal_verb": "需求 '{req_id}' 使用了模态词 '{word}'，请明确这是强制要求还是可选功能？",
    "incomplete_list": "需求 '{req_id}' 包含不完整列表，请确认是否还有其他项？",
    "subjective_term": "需求 '{req_id}' 使用了主观词汇 '{word}'，请提供可量化的标准。",
    "vague_metric": "需求 '{req_id}' 的性能指标模糊，请提供具体的数值目标（如响应时间 < 200ms）。",
    "vague_ux": "需求 '{req_id}' 的用户体验要求模糊，请定义具体的交互标准和验收条件。",
    "unspecified_scope": "需求 '{req_id}' 的兼容/支持范围不明确，请列出具体支持的版本或平台。",
    "vague_security": "需求 '{req_id}' 的安全要求模糊，请明确加密算法、认证方式等具体措施。",
}

LLM_SYSTEM_PROMPT = """You are an expert requirement analyst. Given a PRD document, you must:
1. Extract and structure all requirements
2. Identify ambiguities, vague terms, and missing details
3. Generate specific clarification questions
4. Assess feasibility (technical, resource, timeline) with scores 0.0-1.0
5. Break down requirements into implementable tasks

Respond in JSON with this exact structure:
{
  "ambiguities": [{"requirement_id": "...", "type": "...", "description": "...", "suggestion": "..."}],
  "clarification_questions": ["..."],
  "feasibility": {"overall_score": 0.0, "technical_feasibility": 0.0, "resource_availability": 0.0, "timeline_risk": 0.0, "notes": ["..."]},
  "task_breakdown": [{"id": "TASK-1", "title": "...", "description": "...", "estimated_effort": "S|M|L|XL", "dependencies": [], "assigned_requirement": "REQ-..."}]
}"""


class RequirementAnalysisAgent(BaseAgent):
    agent_type = "requirement_analysis"
    description = "Analyzes PRD documents, extracts requirements, detects ambiguities, assesses feasibility"
    system_prompt = LLM_SYSTEM_PROMPT
    task_type = TaskType.REQUIREMENT_ANALYSIS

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
        self.tools.register("generate_questions", self._tool_generate_questions)

    def process(self, input_data: Any, context: AgentContext) -> AgentResult:
        if isinstance(input_data, PRDDocument):
            prd = input_data
        elif isinstance(input_data, dict):
            try:
                prd = PRDDocument.model_validate(input_data)
            except Exception as e:
                return AgentResult(success=False, errors=[f"Invalid PRD input: {e}"])
        else:
            return AgentResult(success=False, errors=[f"Unsupported input type: {type(input_data)}"])

        spec = RequirementSpec()
        spec.requirements = self._extract_requirements(prd)

        llm_result, token_usage, llm_used = self._try_llm_analysis(prd, spec.requirements)

        if llm_used and llm_result:
            spec.ambiguities = self._parse_llm_ambiguities(llm_result)
            spec.clarification_questions = llm_result.get("clarification_questions", spec.clarification_questions)
            spec.feasibility_assessment = self._parse_llm_feasibility(llm_result)
            spec.task_breakdown = self._parse_llm_tasks(llm_result)
        else:
            spec.ambiguities = self._detect_ambiguities(prd, spec.requirements)
            spec.clarification_questions = self._generate_clarification_questions(spec.ambiguities)
            spec.feasibility_assessment = self._assess_feasibility(prd, spec.requirements)
            spec.task_breakdown = self._break_down_requirements(spec.requirements)

        return AgentResult(
            success=True,
            output=spec,
            token_usage=token_usage,
            llm_used=llm_used,
            metrics={
                "requirement_count": float(len(spec.requirements)),
                "ambiguity_count": float(len(spec.ambiguities)),
                "question_count": float(len(spec.clarification_questions)),
                "feasibility_score": spec.feasibility_assessment.overall_score if spec.feasibility_assessment else 0.0,
                "task_count": float(len(spec.task_breakdown)),
                "llm_used": float(llm_used),
            },
        )

    def _try_llm_analysis(
        self, prd: PRDDocument, requirements: list[Requirement],
    ) -> tuple[dict[str, Any], dict[str, int], bool]:
        req_summaries = []
        for r in requirements:
            req_summaries.append({
                "id": r.id, "title": r.title, "description": r.description,
                "type": r.type.value if hasattr(r.type, "value") else str(r.type),
                "estimated_effort": r.estimated_effort.value if hasattr(r.estimated_effort, "value") else str(r.estimated_effort),
            })

        prd_summary = {
            "id": prd.metadata.id, "title": prd.metadata.title,
            "background": {
                "business_context": prd.background.business_context,
                "user_scenario": prd.background.user_scenario,
            },
            "requirements": req_summaries,
        }

        user_msg = f"Analyze this PRD document and identify ambiguities, assess feasibility, and break down tasks:\n\n{json.dumps(prd_summary, ensure_ascii=False, indent=2)}"
        result, token_usage, llm_used = self._llm_chat_json(user_msg, temperature=0.3)
        return result, token_usage, llm_used

    def _parse_llm_ambiguities(self, llm_result: dict[str, Any]) -> list[Ambiguity]:
        raw = llm_result.get("ambiguities", [])
        ambiguities = []
        for item in raw[:20]:
            if isinstance(item, dict):
                ambiguities.append(Ambiguity(
                    requirement_id=item.get("requirement_id", ""),
                    type=item.get("type", "llm_detected"),
                    description=item.get("description", ""),
                    suggestion=item.get("suggestion", ""),
                ))
        return ambiguities

    def _parse_llm_feasibility(self, llm_result: dict[str, Any]) -> FeasibilityAssessment | None:
        raw = llm_result.get("feasibility")
        if not raw or not isinstance(raw, dict):
            return None
        return FeasibilityAssessment(
            overall_score=max(0.0, min(1.0, float(raw.get("overall_score", 0.0)))),
            technical_feasibility=max(0.0, min(1.0, float(raw.get("technical_feasibility", 0.0)))),
            resource_availability=max(0.0, min(1.0, float(raw.get("resource_availability", 0.0)))),
            timeline_risk=max(0.0, min(1.0, float(raw.get("timeline_risk", 0.0)))),
            notes=raw.get("notes", []),
        )

    def _parse_llm_tasks(self, llm_result: dict[str, Any]) -> list[TaskItem]:
        raw = llm_result.get("task_breakdown", [])
        tasks = []
        for item in raw[:30]:
            if isinstance(item, dict):
                tasks.append(TaskItem(
                    id=item.get("id", f"TASK-{len(tasks)+1}"),
                    title=item.get("title", ""),
                    description=item.get("description", ""),
                    estimated_effort=item.get("estimated_effort", "M"),
                    dependencies=item.get("dependencies", []),
                    assigned_requirement=item.get("assigned_requirement", ""),
                ))
        return tasks

    def _extract_requirements(self, prd: PRDDocument) -> list[Requirement]:
        requirements = list(prd.requirements)
        for req in requirements:
            if not req.description and req.title:
                req.description = req.title
            if req.type == RequirementType.FUNCTIONAL and not req.acceptance_criteria:
                req.acceptance_criteria = [
                    AcceptanceCriterion(criterion=f"Verify {req.title} works as expected", priority="must")
                ]
        return requirements

    def _detect_ambiguities(self, prd: PRDDocument, requirements: list[Requirement]) -> list[Ambiguity]:
        ambiguities: list[Ambiguity] = []
        for req in requirements:
            text = f"{req.title} {req.description}"
            for pattern_def in AMBIGUITY_PATTERNS:
                matches = re.finditer(pattern_def["pattern"], text, re.IGNORECASE)
                for match in matches:
                    ambiguities.append(Ambiguity(
                        requirement_id=req.id, type=pattern_def["type"],
                        description=pattern_def["description"],
                        suggestion=f"Consider clarifying '{match.group()}' in requirement {req.id}",
                    ))
        if not prd.background.business_context:
            ambiguities.append(Ambiguity(type="missing_context", description="PRD lacks business context", suggestion="Add business context"))
        if not prd.background.user_scenario:
            ambiguities.append(Ambiguity(type="missing_scenario", description="PRD lacks user scenario", suggestion="Add user scenarios"))
        return ambiguities

    def _generate_clarification_questions(self, ambiguities: list[Ambiguity]) -> list[str]:
        questions: list[str] = []
        for amb in ambiguities:
            template = CLARIFICATION_TEMPLATES.get(amb.type)
            if template:
                questions.append(template.format(req_id=amb.requirement_id or "general", word=amb.description))
            else:
                questions.append(f"请澄清：{amb.description}")
        return questions

    def _assess_feasibility(self, prd: PRDDocument, requirements: list[Requirement]) -> FeasibilityAssessment:
        tech_score = 0.7
        resource_score = 0.7
        timeline_score = 0.7
        notes: list[str] = []
        high_priority = [r for r in requirements if r.estimated_effort.value in ("L", "XL")]
        if len(high_priority) > 3:
            timeline_score -= 0.2
            notes.append(f"High effort requirements count: {len(high_priority)}")
        non_functional = [r for r in requirements if r.type == RequirementType.NON_FUNCTIONAL]
        if not non_functional and [r for r in requirements if r.type == RequirementType.FUNCTIONAL]:
            notes.append("No non-functional requirements defined")
            tech_score -= 0.1
        if prd.data_models:
            tech_score += 0.1
        if prd.api_contracts:
            tech_score += 0.1
        reqs_without_criteria = [r for r in requirements if not r.acceptance_criteria]
        if reqs_without_criteria:
            resource_score -= 0.1 * len(reqs_without_criteria)
        tech_score = max(0.0, min(1.0, tech_score))
        resource_score = max(0.0, min(1.0, resource_score))
        timeline_score = max(0.0, min(1.0, timeline_score))
        overall = tech_score * 0.4 + resource_score * 0.3 + timeline_score * 0.3
        return FeasibilityAssessment(
            overall_score=round(overall, 2), technical_feasibility=round(tech_score, 2),
            resource_availability=round(resource_score, 2), timeline_risk=round(timeline_score, 2), notes=notes,
        )

    def _break_down_requirements(self, requirements: list[Requirement]) -> list[TaskItem]:
        tasks: list[TaskItem] = []
        task_id = 1
        for req in requirements:
            if req.estimated_effort.value in ("L", "XL"):
                tasks.append(TaskItem(id=f"TASK-{task_id}", title=f"Design: {req.title}", description=f"Create technical design for {req.id}", estimated_effort="S", assigned_requirement=req.id))
                task_id += 1
                tasks.append(TaskItem(id=f"TASK-{task_id}", title=f"Implement: {req.title}", description=f"Implement {req.id}", estimated_effort="M", dependencies=[f"TASK-{task_id - 1}"], assigned_requirement=req.id))
                task_id += 1
                tasks.append(TaskItem(id=f"TASK-{task_id}", title=f"Test: {req.title}", description=f"Write tests for {req.id}", estimated_effort="S", dependencies=[f"TASK-{task_id - 1}"], assigned_requirement=req.id))
                task_id += 1
            else:
                tasks.append(TaskItem(id=f"TASK-{task_id}", title=f"Implement: {req.title}", description=f"Implement and test {req.id}", estimated_effort=req.estimated_effort.value, assigned_requirement=req.id))
                task_id += 1
        return tasks

    def _tool_generate_questions(self, context: str = "", **kwargs: Any) -> list[str]:
        return [f"Question about: {context}"] if context else []
