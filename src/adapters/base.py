from __future__ import annotations

import hashlib
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from src.uds.models import UDSDocument, parse_uds_document
from src.uds.validator import UDSValidator, ValidationResult


@dataclass
class IntermediateDoc:
    raw_content: str = ""
    source_format: str = ""
    source_url: str = ""
    title: str = ""
    sections: dict[str, str] = field(default_factory=dict)
    tables: list[list[list[str]]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    raw_data: Any = None


class DocumentAdapter(ABC):
    def __init__(self) -> None:
        self.validator = UDSValidator()

    @abstractmethod
    def parse(self, raw_content: str | bytes, **kwargs: Any) -> IntermediateDoc:
        pass

    @abstractmethod
    def map_to_uds(self, intermediate: IntermediateDoc) -> dict[str, Any]:
        pass

    def adapt(
        self,
        raw_content: str | bytes,
        **kwargs: Any,
    ) -> tuple[UDSDocument | None, ValidationResult]:
        intermediate = self.parse(raw_content, **kwargs)
        uds_data = self.map_to_uds(intermediate)
        validation = self.validator.validate(uds_data)

        doc = (
            parse_uds_document(uds_data) if validation.is_valid else None
        )

        return doc, validation

    def adapt_unsafe(self, raw_content: str | bytes, **kwargs: Any) -> UDSDocument:
        doc, validation = self.adapt(raw_content, **kwargs)
        if not validation.is_valid:
            errors = "; ".join(str(e) for e in validation.errors)
            raise ValueError(f"Document validation failed: {errors}")
        return doc

    @staticmethod
    def generate_doc_id(prefix: str, title: str) -> str:
        safe_name = re.sub(r"[^a-zA-Z0-9]", "-", title[:30]).strip("-")
        if not safe_name:
            hash_suffix = hashlib.md5(title.encode()).hexdigest()[:8]
            safe_name = f"doc-{hash_suffix}"
        return f"{prefix}-{safe_name}-001"
