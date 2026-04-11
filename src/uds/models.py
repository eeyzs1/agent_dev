from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class DocStatus(StrEnum):
    DRAFT = "draft"
    REVIEW = "review"
    APPROVED = "approved"


class Priority(StrEnum):
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"


class Effort(StrEnum):
    S = "S"
    M = "M"
    L = "L"
    XL = "XL"


class CriterionPriority(StrEnum):
    MUST = "must"
    SHOULD = "should"
    NICE_TO_HAVE = "nice_to_have"


class RequirementType(StrEnum):
    FUNCTIONAL = "functional"
    NON_FUNCTIONAL = "non-functional"


class TestType(StrEnum):
    UNIT = "unit"
    INTEGRATION = "integration"
    E2E = "e2e"
    PERFORMANCE = "performance"


class TestCasePriority(StrEnum):
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"


class RiskProbability(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class DocumentMetadata(BaseModel):
    id: str = Field(..., pattern=r"^(PRD|TDD|TCD)-[a-zA-Z0-9_-]+-\d+$")
    title: str = Field(..., min_length=1, max_length=500)
    author: str = Field(..., min_length=1)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    version: str = Field(default="0.1.0", pattern=r"^\d+\.\d+\.\d+$")
    lock_holder: str | None = None
    last_modified_by: str | None = None


class PRDMetadata(DocumentMetadata):
    id: str = Field(..., pattern=r"^PRD-[a-zA-Z0-9_-]+-\d+$")
    priority: Priority = Priority.P2
    status: DocStatus = DocStatus.DRAFT


class AcceptanceCriterion(BaseModel):
    criterion: str = Field(..., min_length=1)
    priority: CriterionPriority = CriterionPriority.MUST


class Requirement(BaseModel):
    id: str = Field(..., pattern=r"^REQ-\d+$")
    title: str = Field(..., min_length=1)
    type: RequirementType = RequirementType.FUNCTIONAL
    description: str = Field(..., min_length=1)
    acceptance_criteria: list[AcceptanceCriterion] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    estimated_effort: Effort = Effort.M


class DataModelField(BaseModel):
    name: str = Field(..., min_length=1)
    type: str = Field(..., min_length=1)
    required: bool = True
    description: str = ""


class DataModel(BaseModel):
    name: str = Field(..., min_length=1)
    fields: list[DataModelField] = Field(default_factory=list)


class APIContract(BaseModel):
    path: str = Field(..., min_length=1)
    method: Literal["GET", "POST", "PUT", "DELETE", "PATCH"]
    request: dict[str, Any] | None = None
    response: dict[str, Any] | None = None


class UIWireframe(BaseModel):
    page: str = Field(..., min_length=1)
    description: str = ""
    interactions: str = ""


class Background(BaseModel):
    business_context: str = ""
    user_scenario: str = ""
    current_pain_points: str = ""


class PRDDocument(BaseModel):
    document_type: Literal["PRD"] = "PRD"
    metadata: PRDMetadata
    background: Background = Field(default_factory=Background)
    requirements: list[Requirement] = Field(default_factory=list)
    data_models: list[DataModel] = Field(default_factory=list)
    api_contracts: list[APIContract] = Field(default_factory=list)
    ui_wireframes: list[UIWireframe] = Field(default_factory=list)

    @field_validator("requirements")
    @classmethod
    def validate_requirement_ids_unique(cls, v: list[Requirement]) -> list[Requirement]:
        ids = [r.id for r in v]
        if len(ids) != len(set(ids)):
            raise ValueError("Requirement IDs must be unique")
        return v


class TDDMetadata(DocumentMetadata):
    id: str = Field(..., pattern=r"^TDD-[a-zA-Z0-9_-]+-\d+$")
    linked_prd: str | None = Field(None, pattern=r"^PRD-[a-zA-Z0-9_-]+-\d+$")
    status: DocStatus = DocStatus.DRAFT


class Component(BaseModel):
    name: str = Field(..., min_length=1)
    responsibility: str = ""
    tech_stack: str = ""
    interfaces: str = ""


class DataFlow(BaseModel):
    from_component: str = Field(..., alias="from", min_length=1)
    to: str = Field(..., min_length=1)
    data: str = ""
    protocol: Literal["HTTP", "gRPC", "MQ", "WebSocket", "TCP"] = "HTTP"


class TechDecision(BaseModel):
    decision: str = Field(..., min_length=1)
    rationale: str = ""
    alternatives: str = ""
    trade_offs: str = ""


class ImplementationTask(BaseModel):
    task: str = Field(..., min_length=1)
    assignee: str = ""
    dependencies: list[str] = Field(default_factory=list)
    estimated_loc: int = 0


class ImplementationPhase(BaseModel):
    phase: str = Field(..., min_length=1)
    tasks: list[ImplementationTask] = Field(default_factory=list)


class RiskItem(BaseModel):
    risk: str = Field(..., min_length=1)
    probability: RiskProbability = RiskProbability.MEDIUM
    impact: RiskProbability = RiskProbability.MEDIUM
    mitigation: str = ""


class Architecture(BaseModel):
    pattern: str = ""
    components: list[Component] = Field(default_factory=list)


class TDDDocument(BaseModel):
    document_type: Literal["TDD"] = "TDD"
    metadata: TDDMetadata
    architecture: Architecture = Field(default_factory=Architecture)
    data_flow: list[DataFlow] = Field(default_factory=list)
    tech_decisions: list[TechDecision] = Field(default_factory=list)
    implementation_plan: list[ImplementationPhase] = Field(default_factory=list)
    risk_assessment: list[RiskItem] = Field(default_factory=list)


class TCDMetadata(DocumentMetadata):
    id: str = Field(..., pattern=r"^TCD-[a-zA-Z0-9_-]+-\d+$")
    linked_prd: str | None = Field(None, pattern=r"^PRD-[a-zA-Z0-9_-]+-\d+$")
    linked_tdd: str | None = Field(None, pattern=r"^TDD-[a-zA-Z0-9_-]+-\d+$")


class TestStep(BaseModel):
    action: str = Field(..., min_length=1)
    expected: str = ""


class TestCase(BaseModel):
    id: str = Field(..., pattern=r"^TC-\d+$")
    title: str = Field(..., min_length=1)
    preconditions: str = ""
    steps: list[TestStep] = Field(default_factory=list)
    priority: TestCasePriority = TestCasePriority.P1
    linked_requirement: str | None = Field(None, pattern=r"^REQ-\d+$")


class TestSuite(BaseModel):
    name: str = Field(..., min_length=1)
    type: TestType = TestType.UNIT
    coverage_target: float = Field(default=0.8, ge=0.0, le=1.0)
    cases: list[TestCase] = Field(default_factory=list)

    @field_validator("cases")
    @classmethod
    def validate_case_ids_unique(cls, v: list[TestCase]) -> list[TestCase]:
        ids = [c.id for c in v]
        if len(ids) != len(set(ids)):
            raise ValueError("Test case IDs must be unique within a suite")
        return v


class TCDDocument(BaseModel):
    document_type: Literal["TCD"] = "TCD"
    metadata: TCDMetadata
    test_suites: list[TestSuite] = Field(default_factory=list)


UDSDocument = PRDDocument | TDDDocument | TCDDocument


DOCUMENT_TYPE_MAP: dict[str, type[BaseModel]] = {
    "PRD": PRDDocument,
    "TDD": TDDDocument,
    "TCD": TCDDocument,
}


def parse_uds_document(data: dict[str, Any]) -> UDSDocument:
    doc_type = data.get("document_type")
    if doc_type not in DOCUMENT_TYPE_MAP:
        valid_types = list(DOCUMENT_TYPE_MAP)
        raise ValueError(
            f"Unknown document_type: {doc_type}. Must be one of {valid_types}"
        )
    model_cls = DOCUMENT_TYPE_MAP[doc_type]
    return model_cls.model_validate(data)
