from __future__ import annotations

import re
from typing import Any

from src.adapters.base import DocumentAdapter, IntermediateDoc


class MarkdownAdapter(DocumentAdapter):
    HEADER_PATTERN = re.compile(r"^(#{1,6})\s+(.+)$", re.MULTILINE)
    LIST_PATTERN = re.compile(r"^[\s]*[-*+]\s+(.+)$", re.MULTILINE)
    TABLE_ROW_PATTERN = re.compile(r"^\|(.+)\|$", re.MULTILINE)
    TABLE_SEPARATOR = re.compile(r"^\|[\s:-]+\|$", re.MULTILINE)

    def parse(self, raw_content: str | bytes, **kwargs: Any) -> IntermediateDoc:
        if isinstance(raw_content, bytes):
            raw_content = raw_content.decode("utf-8")

        sections = self._extract_sections(raw_content)
        tables = self._extract_tables(raw_content)
        title = self._extract_title(raw_content)

        return IntermediateDoc(
            raw_content=raw_content,
            source_format="markdown",
            title=title,
            sections=sections,
            tables=tables,
        )

    def map_to_uds(self, intermediate: IntermediateDoc) -> dict[str, Any]:
        doc_type = self._detect_document_type(intermediate)

        if doc_type == "PRD":
            return self._map_to_prd(intermediate)
        elif doc_type == "TDD":
            return self._map_to_tdd(intermediate)
        elif doc_type == "TCD":
            return self._map_to_tcd(intermediate)

        return self._map_to_prd(intermediate)

    def _extract_sections(self, content: str) -> dict[str, str]:
        sections: dict[str, str] = {}
        lines = content.split("\n")
        current_heading = ""
        current_content: list[str] = []

        for line in lines:
            header_match = self.HEADER_PATTERN.match(line)
            if header_match:
                if current_heading:
                    sections[current_heading] = "\n".join(current_content).strip()
                current_heading = header_match.group(2).strip()
                current_content = []
            else:
                if current_heading:
                    current_content.append(line)

        if current_heading:
            sections[current_heading] = "\n".join(current_content).strip()

        return sections

    def _extract_tables(self, content: str) -> list[list[list[str]]]:
        tables: list[list[list[str]]] = []
        lines = content.split("\n")
        current_table: list[list[str]] = []
        in_table = False

        for line in lines:
            stripped = line.strip()
            row_match = self.TABLE_ROW_PATTERN.match(stripped)
            if row_match:
                if self.TABLE_SEPARATOR.match(stripped):
                    continue
                cells = [c.strip() for c in row_match.group(1).split("|")]
                current_table.append(cells)
                in_table = True
            else:
                if in_table and current_table:
                    tables.append(current_table)
                    current_table = []
                    in_table = False

        if current_table:
            tables.append(current_table)

        return tables

    def _extract_title(self, content: str) -> str:
        match = self.HEADER_PATTERN.search(content)
        if match:
            return match.group(2).strip()
        first_line = content.strip().split("\n")[0] if content.strip() else ""
        return first_line.strip("#").strip()

    def _detect_document_type(self, intermediate: IntermediateDoc) -> str:
        content_lower = intermediate.raw_content.lower()
        section_keys_lower = {k.lower(): k for k in intermediate.sections}

        prd_indicators = ["需求", "requirement", "prd", "验收标准", "acceptance"]
        tdd_indicators = ["技术方案", "架构", "architecture", "tdd", "实现计划"]
        tcd_indicators = ["测试用例", "test case", "tcd", "测试套件", "test suite"]

        prd_score = sum(
            1 for ind in prd_indicators
            if ind in content_lower or ind in section_keys_lower
        )
        tdd_score = sum(
            1 for ind in tdd_indicators
            if ind in content_lower or ind in section_keys_lower
        )
        tcd_score = sum(
            1 for ind in tcd_indicators
            if ind in content_lower or ind in section_keys_lower
        )

        scores = {"PRD": prd_score, "TDD": tdd_score, "TCD": tcd_score}
        return max(scores, key=scores.get) if max(scores.values()) > 0 else "PRD"

    def _map_to_prd(self, intermediate: IntermediateDoc) -> dict[str, Any]:
        sections = intermediate.sections
        requirements = self._extract_requirements(sections)
        data_models = self._extract_data_models(intermediate.tables)
        api_contracts = self._extract_api_contracts(sections)

        return {
            "document_type": "PRD",
            "metadata": {
                "id": self.generate_doc_id("PRD", intermediate.title),
                "title": intermediate.title,
                "author": "markdown_adapter",
            },
            "background": {
                "business_context": sections.get("背景", sections.get("Background", "")),
                "user_scenario": sections.get("用户场景", sections.get("User Scenario", "")),
                "current_pain_points": sections.get("痛点", sections.get("Pain Points", "")),
            },
            "requirements": requirements,
            "data_models": data_models,
            "api_contracts": api_contracts,
        }

    def _map_to_tdd(self, intermediate: IntermediateDoc) -> dict[str, Any]:
        sections = intermediate.sections
        components = self._extract_components(intermediate.tables)
        decisions = self._extract_decisions(sections)

        return {
            "document_type": "TDD",
            "metadata": {
                "id": self.generate_doc_id("TDD", intermediate.title),
                "title": intermediate.title,
                "author": "markdown_adapter",
            },
            "architecture": {
                "pattern": sections.get("架构模式", sections.get("Architecture Pattern", "")),
                "components": components,
            },
            "data_flow": self._extract_data_flows(intermediate.tables),
            "tech_decisions": decisions,
            "implementation_plan": self._extract_impl_plan(sections),
            "risk_assessment": self._extract_risks(intermediate.tables),
        }

    def _map_to_tcd(self, intermediate: IntermediateDoc) -> dict[str, Any]:
        test_suites = self._extract_test_suites(intermediate.tables, intermediate.sections)

        return {
            "document_type": "TCD",
            "metadata": {
                "id": self.generate_doc_id("TCD", intermediate.title),
                "title": intermediate.title,
                "author": "markdown_adapter",
            },
            "test_suites": test_suites,
        }

    def _extract_requirements(self, sections: dict[str, str]) -> list[dict[str, Any]]:
        requirements: list[dict[str, Any]] = []
        req_section = sections.get("需求", sections.get("Requirements", ""))

        if not req_section:
            return requirements

        lines = req_section.split("\n")
        req_id = 1
        current_req: dict[str, Any] | None = None

        for line in lines:
            line = line.strip()
            if not line:
                continue

            list_match = self.LIST_PATTERN.match(line)
            if list_match:
                text = list_match.group(1).strip()
                if current_req is not None:
                    current_req["acceptance_criteria"].append({"criterion": text})
                else:
                    current_req = {
                        "id": f"REQ-{req_id}",
                        "title": text[:100],
                        "description": text,
                        "acceptance_criteria": [],
                    }
                    requirements.append(current_req)
                    req_id += 1
            else:
                current_req = None

        return requirements

    def _extract_data_models(self, tables: list[list[list[str]]]) -> list[dict[str, Any]]:
        models: list[dict[str, Any]] = []
        for table in tables:
            if len(table) < 2:
                continue
            header = [h.lower() for h in table[0]]
            field_keywords = ["字段", "field", "名称", "name", "类型", "type"]
            if any(kw in " ".join(header) for kw in field_keywords):
                fields: list[dict[str, Any]] = []
                for row in table[1:]:
                    if len(row) >= 2:
                        fields.append({
                            "name": row[0],
                            "type": row[1] if len(row) > 1 else "string",
                            "required": True,
                            "description": row[2] if len(row) > 2 else "",
                        })
                models.append({"name": "Model", "fields": fields})
        return models

    def _extract_api_contracts(self, sections: dict[str, str]) -> list[dict[str, Any]]:
        contracts: list[dict[str, Any]] = []
        api_section = sections.get("API", sections.get("接口", ""))

        if not api_section:
            return contracts

        api_pattern = re.compile(r"(GET|POST|PUT|DELETE|PATCH)\s+(/\S+)", re.IGNORECASE)
        for match in api_pattern.finditer(api_section):
            contracts.append({
                "path": match.group(2),
                "method": match.group(1).upper(),
            })

        return contracts

    def _extract_components(self, tables: list[list[list[str]]]) -> list[dict[str, Any]]:
        components: list[dict[str, Any]] = []
        for table in tables:
            if len(table) < 2:
                continue
            header = [h.lower() for h in table[0]]
            comp_keywords = ["组件", "component", "职责", "responsibility"]
            if any(kw in " ".join(header) for kw in comp_keywords):
                for row in table[1:]:
                    if row:
                        components.append({
                            "name": row[0],
                            "responsibility": row[1] if len(row) > 1 else "",
                            "tech_stack": row[2] if len(row) > 2 else "",
                        })
        return components

    def _extract_decisions(self, sections: dict[str, str]) -> list[dict[str, Any]]:
        decisions: list[dict[str, Any]] = []
        dec_section = sections.get("技术决策", sections.get("Tech Decisions", ""))

        if not dec_section:
            return decisions

        lines = dec_section.split("\n")
        for line in lines:
            line = line.strip()
            if not line:
                continue
            list_match = self.LIST_PATTERN.match(line)
            if list_match:
                decisions.append({"decision": list_match.group(1).strip()})

        return decisions

    def _extract_data_flows(self, tables: list[list[list[str]]]) -> list[dict[str, Any]]:
        flows: list[dict[str, Any]] = []
        for table in tables:
            if len(table) < 2:
                continue
            header = [h.lower() for h in table[0]]
            if any(kw in " ".join(header) for kw in ["from", "源", "to", "目标"]):
                for row in table[1:]:
                    if len(row) >= 2:
                        flows.append({
                            "from": row[0],
                            "to": row[1],
                            "data": row[2] if len(row) > 2 else "",
                            "protocol": row[3] if len(row) > 3 else "HTTP",
                        })
        return flows

    def _extract_impl_plan(self, sections: dict[str, str]) -> list[dict[str, Any]]:
        plan: list[dict[str, Any]] = []
        impl_section = sections.get("实现计划", sections.get("Implementation Plan", ""))

        if not impl_section:
            return plan

        lines = impl_section.split("\n")
        current_phase: dict[str, Any] | None = None

        for line in lines:
            line = line.strip()
            if not line:
                continue

            is_heading = line.startswith("#")
            is_plain = (
                line
                and not line.startswith("-")
                and not line.startswith("*")
            )
            if is_heading or is_plain:
                if current_phase:
                    plan.append(current_phase)
                current_phase = {"phase": line.lstrip("#").strip(), "tasks": []}
            elif current_phase is not None:
                list_match = self.LIST_PATTERN.match(line)
                if list_match:
                    current_phase["tasks"].append({"task": list_match.group(1).strip()})

        if current_phase:
            plan.append(current_phase)

        return plan

    def _extract_risks(self, tables: list[list[list[str]]]) -> list[dict[str, Any]]:
        risks: list[dict[str, Any]] = []
        for table in tables:
            if len(table) < 2:
                continue
            header = [h.lower() for h in table[0]]
            if any(kw in " ".join(header) for kw in ["风险", "risk", "概率", "probability"]):
                for row in table[1:]:
                    if row:
                        prob = row[1].lower() if len(row) > 1 else "medium"
                        impact = row[2].lower() if len(row) > 2 else "medium"
                        valid_levels = {"high", "medium", "low"}
                        if prob not in valid_levels:
                            prob = "medium"
                        if impact not in valid_levels:
                            impact = "medium"
                        risks.append({
                            "risk": row[0],
                            "probability": prob,
                            "impact": impact,
                            "mitigation": row[3] if len(row) > 3 else "",
                        })
        return risks

    def _extract_test_suites(
        self, tables: list[list[list[str]]], sections: dict[str, str]
    ) -> list[dict[str, Any]]:
        suites: list[dict[str, Any]] = []

        for table in tables:
            if len(table) < 2:
                continue
            header = [h.lower() for h in table[0]]
            if any(kw in " ".join(header) for kw in ["测试", "test", "用例", "case"]):
                cases: list[dict[str, Any]] = []
                for i, row in enumerate(table[1:]):
                    cases.append({
                        "id": f"TC-{i + 1}",
                        "title": row[0] if row else f"Test Case {i + 1}",
                        "steps": (
                            [{"action": row[1], "expected": row[2]}]
                            if len(row) > 2
                            else [{"action": row[0] if row else ""}]
                        ),
                    })
                suites.append({
                    "name": "Imported Test Suite",
                    "type": "unit",
                    "cases": cases,
                })

        return suites
