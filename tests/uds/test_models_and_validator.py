from src.uds.models import (
    PRDDocument,
    TDDDocument,
    TCDDocument,
    PRDMetadata,
    TDDMetadata,
    TCDMetadata,
    Requirement,
    AcceptanceCriterion,
    Background,
    parse_uds_document,
)
from src.uds.validator import UDSValidator, ValidationResult


class TestPRDModel:
    def test_valid_prd(self):
        doc = PRDDocument(
            metadata=PRDMetadata(id="PRD-test-001", title="Test PRD", author="test"),
            background=Background(business_context="test context"),
            requirements=[
                Requirement(id="REQ-1", title="Test Req", description="A test requirement"),
            ],
        )
        assert doc.document_type == "PRD"
        assert doc.metadata.id == "PRD-test-001"
        assert len(doc.requirements) == 1

    def test_prd_default_values(self):
        doc = PRDDocument(
            metadata=PRDMetadata(id="PRD-test-002", title="Minimal PRD", author="test"),
        )
        assert doc.metadata.priority.value == "P2"
        assert doc.metadata.status.value == "draft"
        assert doc.metadata.version == "0.1.0"
        assert doc.requirements == []
        assert doc.data_models == []

    def test_prd_rejects_duplicate_requirement_ids(self):
        import pytest
        with pytest.raises(Exception):
            PRDDocument(
                metadata=PRDMetadata(id="PRD-test-003", title="Dup PRD", author="test"),
                requirements=[
                    Requirement(id="REQ-1", title="Req 1", description="First"),
                    Requirement(id="REQ-1", title="Req 2", description="Second"),
                ],
            )

    def test_prd_rejects_invalid_id(self):
        import pytest
        with pytest.raises(Exception):
            PRDMetadata(id="INVALID-ID", title="Bad ID", author="test")


class TestTDDModel:
    def test_valid_tdd(self):
        doc = TDDDocument(
            metadata=TDDMetadata(id="TDD-test-001", title="Test TDD", author="test"),
        )
        assert doc.document_type == "TDD"
        assert doc.metadata.linked_prd is None

    def test_tdd_with_linked_prd(self):
        doc = TDDDocument(
            metadata=TDDMetadata(
                id="TDD-test-002", title="Test TDD", author="test", linked_prd="PRD-test-001"
            ),
        )
        assert doc.metadata.linked_prd == "PRD-test-001"


class TestTCDModel:
    def test_valid_tcd(self):
        doc = TCDDocument(
            metadata=TCDMetadata(id="TCD-test-001", title="Test TCD", author="test"),
        )
        assert doc.document_type == "TCD"

    def test_tcd_coverage_target_validation(self):
        import pytest
        with pytest.raises(Exception):
            TCDDocument(
                metadata=TCDMetadata(id="TCD-test-002", title="Bad Coverage", author="test"),
                test_suites=[{"name": "Suite", "coverage_target": 1.5}],
            )


class TestParseUDSDocument:
    def test_parse_prd(self):
        data = {
            "document_type": "PRD",
            "metadata": {"id": "PRD-parse-001", "title": "Parsed PRD", "author": "test"},
        }
        doc = parse_uds_document(data)
        assert isinstance(doc, PRDDocument)

    def test_parse_tdd(self):
        data = {
            "document_type": "TDD",
            "metadata": {"id": "TDD-parse-001", "title": "Parsed TDD", "author": "test"},
        }
        doc = parse_uds_document(data)
        assert isinstance(doc, TDDDocument)

    def test_parse_tcd(self):
        data = {
            "document_type": "TCD",
            "metadata": {"id": "TCD-parse-001", "title": "Parsed TCD", "author": "test"},
        }
        doc = parse_uds_document(data)
        assert isinstance(doc, TCDDocument)

    def test_parse_unknown_type_raises(self):
        import pytest
        with pytest.raises(ValueError, match="Unknown document_type"):
            parse_uds_document({"document_type": "UNKNOWN"})


class TestUDSValidator:
    def setup_method(self):
        self.validator = UDSValidator()

    def test_valid_prd_passes(self):
        data = {
            "document_type": "PRD",
            "metadata": {"id": "PRD-val-001", "title": "Valid PRD", "author": "test"},
            "requirements": [
                {"id": "REQ-1", "title": "Req 1", "description": "Test", "acceptance_criteria": [{"criterion": "AC1"}]},
            ],
        }
        result = self.validator.validate(data)
        assert result.is_valid
        assert len(result.errors) == 0

    def test_missing_document_type_fails(self):
        result = self.validator.validate({"metadata": {"id": "PRD-x-1", "title": "No Type", "author": "test"}})
        assert not result.is_valid

    def test_unknown_document_type_fails(self):
        result = self.validator.validate({"document_type": "UNKNOWN", "metadata": {}})
        assert not result.is_valid

    def test_prd_no_requirements_warns(self):
        data = {
            "document_type": "PRD",
            "metadata": {"id": "PRD-val-002", "title": "Empty PRD", "author": "test"},
        }
        result = self.validator.validate(data)
        assert result.is_valid
        assert len(result.warnings) > 0

    def test_prd_dependency_on_nonexistent_requirement(self):
        data = {
            "document_type": "PRD",
            "metadata": {"id": "PRD-val-003", "title": "Bad Dep PRD", "author": "test"},
            "requirements": [
                {"id": "REQ-1", "title": "Req 1", "description": "Test", "dependencies": ["REQ-999"]},
            ],
        }
        result = self.validator.validate(data)
        assert not result.is_valid

    def test_tdd_no_linked_prd_warns(self):
        data = {
            "document_type": "TDD",
            "metadata": {"id": "TDD-val-001", "title": "Orphan TDD", "author": "test"},
        }
        result = self.validator.validate(data)
        assert result.is_valid
        assert any("linked_prd" in w.path for w in result.warnings)

    def test_tcd_no_linked_prd_warns(self):
        data = {
            "document_type": "TCD",
            "metadata": {"id": "TCD-val-001", "title": "Orphan TCD", "author": "test"},
        }
        result = self.validator.validate(data)
        assert result.is_valid
        assert any("linked_prd" in w.path for w in result.warnings)

    def test_validation_result_str(self):
        result = ValidationResult(is_valid=False, errors=[], warnings=[])
        result.add_error("field", "bad value")
        result.add_warning("other", "might be wrong")
        text = str(result)
        assert "Errors" in text
        assert "Warnings" in text
