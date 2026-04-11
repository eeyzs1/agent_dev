from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from src.uds.models import DOCUMENT_TYPE_MAP, parse_uds_document

SCHEMAS_DIR = Path(__file__).parent.parent / "schemas"


@dataclass
class ValidationError:
    path: str
    message: str
    severity: str = "error"

    def __str__(self) -> str:
        return f"[{self.severity.upper()}] {self.path}: {self.message}"


@dataclass
class ValidationResult:
    is_valid: bool = True
    errors: list[ValidationError] = field(default_factory=list)
    warnings: list[ValidationError] = field(default_factory=list)
    document_type: str = ""
    document_id: str = ""

    def add_error(self, path: str, message: str) -> None:
        self.errors.append(ValidationError(path=path, message=message))
        self.is_valid = False

    def add_warning(self, path: str, message: str) -> None:
        self.warnings.append(ValidationError(path=path, message=message, severity="warning"))

    def __str__(self) -> str:
        header = (
            f"ValidationResult(valid={self.is_valid}, "
            f"doc_type={self.document_type}, id={self.document_id})"
        )
        lines = [header]
        if self.errors:
            lines.append(f"  Errors ({len(self.errors)}):")
            for e in self.errors:
                lines.append(f"    {e}")
        if self.warnings:
            lines.append(f"  Warnings ({len(self.warnings)}):")
            for w in self.warnings:
                lines.append(f"    {w}")
        return "\n".join(lines)


class UDSValidator:
    def validate(self, data: dict[str, Any]) -> ValidationResult:
        result = ValidationResult()

        doc_type = data.get("document_type")
        if not doc_type:
            result.add_error("document_type", "document_type is required")
            return result

        if doc_type not in DOCUMENT_TYPE_MAP:
            result.add_error("document_type", f"Unknown document_type: {doc_type}")
            return result

        result.document_type = doc_type

        metadata = data.get("metadata", {})
        result.document_id = metadata.get("id", "unknown")

        try:
            parse_uds_document(data)
        except Exception as e:
            result.add_error("root", str(e))
            return result

        self._validate_business_rules(data, result)

        return result

    def validate_file(self, file_path: Path) -> ValidationResult:
        content = file_path.read_text(encoding="utf-8")

        if file_path.suffix in (".yaml", ".yml"):
            data = yaml.safe_load(content)
        elif file_path.suffix == ".json":
            data = json.loads(content)
        else:
            result = ValidationResult()
            result.add_error("file", f"Unsupported file format: {file_path.suffix}")
            return result

        if not isinstance(data, dict):
            result = ValidationResult()
            result.add_error("file", "File content must be a JSON/YAML object")
            return result

        return self.validate(data)

    def _validate_business_rules(self, data: dict[str, Any], result: ValidationResult) -> None:
        doc_type = data.get("document_type")

        if doc_type == "PRD":
            self._validate_prd_rules(data, result)
        elif doc_type == "TDD":
            self._validate_tdd_rules(data, result)
        elif doc_type == "TCD":
            self._validate_tcd_rules(data, result)

    def _validate_prd_rules(self, data: dict[str, Any], result: ValidationResult) -> None:
        requirements = data.get("requirements", [])
        if not requirements:
            result.add_warning("requirements", "PRD has no requirements defined")
            return

        for i, req in enumerate(requirements):
            path_prefix = f"requirements[{i}]"
            if not req.get("acceptance_criteria"):
                result.add_warning(
                    f"{path_prefix}.acceptance_criteria",
                    f"Requirement '{req.get('id', i)}' has no acceptance criteria",
                )
            if req.get("type") == "functional" and not req.get("description"):
                result.add_warning(
                    f"{path_prefix}.description",
                    f"Functional requirement '{req.get('id', i)}' should have a description",
                )

        dep_ids = {r.get("id") for r in requirements}
        for i, req in enumerate(requirements):
            for dep in req.get("dependencies", []):
                if dep not in dep_ids:
                    result.add_error(
                        f"requirements[{i}].dependencies",
                        f"Requirement '{req.get('id', i)}' depends on non-existent '{dep}'",
                    )

    def _validate_tdd_rules(self, data: dict[str, Any], result: ValidationResult) -> None:
        metadata = data.get("metadata", {})
        if not metadata.get("linked_prd"):
            result.add_warning("metadata.linked_prd", "TDD should link to a PRD")

        architecture = data.get("architecture", {})
        if not architecture.get("pattern"):
            result.add_warning("architecture.pattern", "Architecture pattern not specified")

        impl_plan = data.get("implementation_plan", [])
        if not impl_plan:
            result.add_warning("implementation_plan", "No implementation plan defined")

    def _validate_tcd_rules(self, data: dict[str, Any], result: ValidationResult) -> None:
        metadata = data.get("metadata", {})
        if not metadata.get("linked_prd"):
            result.add_warning("metadata.linked_prd", "TCD should link to a PRD")

        test_suites = data.get("test_suites", [])
        if not test_suites:
            result.add_warning("test_suites", "No test suites defined")
            return

        for i, suite in enumerate(test_suites):
            if not suite.get("cases"):
                result.add_warning(
                    f"test_suites[{i}].cases",
                    f"Test suite '{suite.get('name', i)}' has no test cases",
                )
