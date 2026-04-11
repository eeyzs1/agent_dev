from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from src.agents.base import AgentContext, AgentResult, BaseAgent, ToolRegistry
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
    {
        "pattern": r"(?:应该|需要|可以|shall|should|may|might|could)",
        "type": "modal_verb",
        "description": "Modal verb indicates uncertainty",
    },
    {
        "pattern": r"(?:等等|etc\.|and so on|…|\.\.\.)",
        "type": "incomplete_list",
        "description": "Incomplete list detected",
    },
    {
        "pattern": r"(?:适当|合理|足够|proper|reasonable|adequate|appropriate)",
        "type": "subjective_term",
        "description": "Subjective term lacks measurable criteria",
    },
    {
        "pattern": r"(?:快速|高效|稳定|fast|efficient|stable|performant)",
        "type": "vague_metric",
        "description": "Vague performance metric without numbers",
    },
    {
        "pattern": r"(?:用户友好|易用|user.?friendly|easy|simple)",
        "type": "vague_ux",
        "description": "Vague UX requirement without specifics",
    },
    {
        "pattern": r"(?:兼容|支持|compatible|support)(?!.*(?:版本|version|浏览器|browser))",
        "type": "unspecified_scope",
        "description": "Compatibility/support without specifying scope",
    },
    {
        "pattern": r"(?:安全|secure|safe)(?!.*(?:加密|认证|授权|encrypt|auth))",
        "type": "vague_security",
        "description": "Security requirement without specifics",
    },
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


class RequirementAnalysisAgent(BaseAgent):
    agent_type = "requirement_analysis"
    description = (
        "Analyzes PRD documents, extracts requirements, "
        "detects ambiguities, assesses feasibility"
    )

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
            "generate_questions", self._tool_generate_questions,
        )

    def process(self, input_data: Any, context: AgentContext) -> AgentResult:
        if isinstance(input_data, PRDDocument):
            prd = input_data
        elif isinstance(input_data, dict):
            try:
                prd = PRDDocument.model_validate(input_data)
            except Exception as e:
                return AgentResult(success=False, errors=[f"Invalid PRD input: {e}"])
        else:
            return AgentResult(
                success=False,
                errors=[f"Unsupported input type: {type(input_data)}"],
            )

        spec = RequirementSpec()

        spec.requirements = self._extract_requirements(prd)

        spec.ambiguities = self._detect_ambiguities(prd, spec.requirements)

        spec.clarification_questions = self._generate_clarification_questions(spec.ambiguities)

        spec.feasibility_assessment = self._assess_feasibility(prd, spec.requirements)

        spec.task_breakdown = self._break_down_requirements(spec.requirements)

        return AgentResult(
            success=True,
            output=spec,
            metrics={
                "requirement_count": float(len(spec.requirements)),
                "ambiguity_count": float(len(spec.ambiguities)),
                "question_count": float(len(spec.clarification_questions)),
                "feasibility_score": (
                    spec.feasibility_assessment.overall_score
                    if spec.feasibility_assessment
                    else 0.0
                ),
                "task_count": float(len(spec.task_breakdown)),
            },
        )

    def _extract_requirements(self, prd: PRDDocument) -> list[Requirement]:
        requirements = list(prd.requirements)

        for req in requirements:
            if not req.description and req.title:
                req.description = req.title

            if req.type == RequirementType.FUNCTIONAL and not req.acceptance_criteria:
                req.acceptance_criteria = [
                    AcceptanceCriterion(
                        criterion=f"Verify {req.title} works as expected",
                        priority="must",
                    )
                ]

        return requirements

    def _detect_ambiguities(
        self,
        prd: PRDDocument,
        requirements: list[Requirement],
    ) -> list[Ambiguity]:
        ambiguities: list[Ambiguity] = []

        for req in requirements:
            text = f"{req.title} {req.description}"
            for pattern_def in AMBIGUITY_PATTERNS:
                matches = re.finditer(pattern_def["pattern"], text, re.IGNORECASE)
                for match in matches:
                    ambiguities.append(Ambiguity(
                        requirement_id=req.id,
                        type=pattern_def["type"],
                        description=pattern_def["description"],
                        suggestion=f"Consider clarifying '{match.group()}' in requirement {req.id}",
                    ))

        if not prd.background.business_context:
            ambiguities.append(Ambiguity(
                type="missing_context",
                description="PRD lacks business context",
                suggestion="Add business context to help AI understand the requirements",
            ))

        if not prd.background.user_scenario:
            ambiguities.append(Ambiguity(
                type="missing_scenario",
                description="PRD lacks user scenario",
                suggestion="Add user scenarios to clarify who the users are and what they need",
            ))

        return ambiguities

    def _generate_clarification_questions(self, ambiguities: list[Ambiguity]) -> list[str]:
        questions: list[str] = []

        for amb in ambiguities:
            template = CLARIFICATION_TEMPLATES.get(amb.type)
            if template:
                question = template.format(
                    req_id=amb.requirement_id or "general",
                    word=amb.description,
                )
                questions.append(question)
            else:
                questions.append(f"请澄清：{amb.description}")

        return questions

    def _assess_feasibility(
        self,
        prd: PRDDocument,
        requirements: list[Requirement],
    ) -> FeasibilityAssessment:
        tech_score = 0.7
        resource_score = 0.7
        timeline_score = 0.7
        notes: list[str] = []

        high_priority = [r for r in requirements if r.estimated_effort.value in ("L", "XL")]
        if len(high_priority) > 3:
            timeline_score -= 0.2
            notes.append(
                f"High effort requirements count: "
                f"{len(high_priority)}, may impact timeline"
            )

        functional_reqs = [
            r for r in requirements
            if r.type == RequirementType.FUNCTIONAL
        ]
        non_functional = [
            r for r in requirements
            if r.type == RequirementType.NON_FUNCTIONAL
        ]
        if not non_functional and functional_reqs:
            notes.append(
                "No non-functional requirements defined, "
                "consider adding performance/security requirements"
            )
            tech_score -= 0.1

        if prd.data_models:
            tech_score += 0.1
            notes.append("Data models defined, reduces implementation ambiguity")

        if prd.api_contracts:
            tech_score += 0.1
            notes.append("API contracts defined, facilitates parallel development")

        reqs_without_criteria = [r for r in requirements if not r.acceptance_criteria]
        if reqs_without_criteria:
            resource_score -= 0.1 * len(reqs_without_criteria)
            notes.append(f"{len(reqs_without_criteria)} requirements lack acceptance criteria")

        tech_score = max(0.0, min(1.0, tech_score))
        resource_score = max(0.0, min(1.0, resource_score))
        timeline_score = max(0.0, min(1.0, timeline_score))

        overall = (tech_score * 0.4 + resource_score * 0.3 + timeline_score * 0.3)

        return FeasibilityAssessment(
            overall_score=round(overall, 2),
            technical_feasibility=round(tech_score, 2),
            resource_availability=round(resource_score, 2),
            timeline_risk=round(timeline_score, 2),
            notes=notes,
        )

    def _break_down_requirements(self, requirements: list[Requirement]) -> list[TaskItem]:
        tasks: list[TaskItem] = []
        task_id = 1

        for req in requirements:
            if req.estimated_effort.value in ("L", "XL"):
                tasks.append(TaskItem(
                    id=f"TASK-{task_id}",
                    title=f"Design: {req.title}",
                    description=f"Create technical design for {req.id}",
                    estimated_effort="S",
                    assigned_requirement=req.id,
                ))
                task_id += 1

                tasks.append(TaskItem(
                    id=f"TASK-{task_id}",
                    title=f"Implement: {req.title}",
                    description=f"Implement {req.id}",
                    estimated_effort="M",
                    dependencies=[f"TASK-{task_id - 1}"],
                    assigned_requirement=req.id,
                ))
                task_id += 1

                tasks.append(TaskItem(
                    id=f"TASK-{task_id}",
                    title=f"Test: {req.title}",
                    description=f"Write tests for {req.id}",
                    estimated_effort="S",
                    dependencies=[f"TASK-{task_id - 1}"],
                    assigned_requirement=req.id,
                ))
                task_id += 1
            else:
                tasks.append(TaskItem(
                    id=f"TASK-{task_id}",
                    title=f"Implement: {req.title}",
                    description=f"Implement and test {req.id}",
                    estimated_effort=req.estimated_effort.value,
                    assigned_requirement=req.id,
                ))
                task_id += 1

        return tasks

    def _tool_generate_questions(self, context: str = "", **kwargs: Any) -> list[str]:
        return [f"Question about: {context}"] if context else []
