from __future__ import annotations

from typing import Any

from src.adapters.base import DocumentAdapter, IntermediateDoc
from src.uds.models import UDSDocument, parse_uds_document
from src.uds.validator import UDSValidator as UDSValidator


class EnhancerAdapter(DocumentAdapter):
    def __init__(self, llm_client: Any = None) -> None:
        super().__init__()
        self.llm_client = llm_client

    def parse(self, raw_content: str | bytes, **kwargs: Any) -> IntermediateDoc:
        if isinstance(raw_content, bytes):
            raw_content = raw_content.decode("utf-8")
        return IntermediateDoc(
            raw_content=raw_content,
            source_format="uds_json",
        )

    def map_to_uds(self, intermediate: IntermediateDoc) -> dict[str, Any]:
        import json

        try:
            return json.loads(intermediate.raw_content)
        except json.JSONDecodeError:
            return {}

    def enhance(self, document: UDSDocument) -> UDSDocument:
        data = document.model_dump()
        enhanced_data = self._fill_missing_fields(data)
        return parse_uds_document(enhanced_data)

    def _fill_missing_fields(self, data: dict[str, Any]) -> dict[str, Any]:
        doc_type = data.get("document_type")

        if doc_type == "PRD":
            return self._enhance_prd(data)
        elif doc_type == "TDD":
            return self._enhance_tdd(data)
        elif doc_type == "TCD":
            return self._enhance_tcd(data)
        return data

    def _enhance_prd(self, data: dict[str, Any]) -> dict[str, Any]:
        for req in data.get("requirements", []):
            if not req.get("acceptance_criteria"):
                req["acceptance_criteria"] = [
                    {
                        "criterion": (
                            f"Verify {req.get('title', 'requirement')} "
                            "works as expected"
                        ),
                        "priority": "must",
                    }
                ]
            if not req.get("description") and req.get("title"):
                req["description"] = f"Implementation of {req['title']}"

        background = data.get("background", {})
        if not background.get("business_context") and data.get("metadata", {}).get("title"):
            background["business_context"] = f"Background for {data['metadata']['title']}"
        data["background"] = background

        return data

    def _enhance_tdd(self, data: dict[str, Any]) -> dict[str, Any]:
        for decision in data.get("tech_decisions", []):
            if not decision.get("rationale"):
                decision["rationale"] = f"Chosen for {decision.get('decision', 'this approach')}"

        for risk in data.get("risk_assessment", []):
            if not risk.get("mitigation"):
                risk["mitigation"] = (
                    f"Monitor and address "
                    f"{risk.get('risk', 'this risk')} proactively"
                )

        return data

    def _enhance_tcd(self, data: dict[str, Any]) -> dict[str, Any]:
        for suite in data.get("test_suites", []):
            for case in suite.get("cases", []):
                if not case.get("steps"):
                    case["steps"] = [
                        {"action": f"Execute {case.get('title', 'test')}", "expected": "Pass"}
                    ]
        return data
