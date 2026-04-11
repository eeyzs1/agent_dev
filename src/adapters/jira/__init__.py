from __future__ import annotations

from typing import Any

from src.adapters.base import DocumentAdapter, IntermediateDoc


class JiraAdapter(DocumentAdapter):
    def parse(self, raw_content: str | bytes, **kwargs: Any) -> IntermediateDoc:
        import json

        if isinstance(raw_content, bytes):
            raw_content = raw_content.decode("utf-8")

        try:
            data = json.loads(raw_content)
        except json.JSONDecodeError:
            data = {"issues": []}

        issues = data if isinstance(data, list) else data.get("issues", [])
        if not isinstance(issues, list):
            issues = [issues] if issues else []

        sections: dict[str, str] = {}
        title = ""

        for issue in issues:
            fields = issue.get("fields", {})
            summary = fields.get("summary", issue.get("key", "Unknown"))
            description = fields.get("description", "")
            status = fields.get("status", {}).get("name", "")
            priority = fields.get("priority", {}).get("name", "Medium")
            issue_type = fields.get("issuetype", {}).get("name", "Task")

            if not title:
                title = f"Jira Export - {summary}"

            section_key = f"{issue.get('key', 'UNKNOWN')}: {summary}"
            section_content = (
                f"Type: {issue_type}\nPriority: {priority}\n"
                f"Status: {status}\n\n{description}"
            )
            sections[section_key] = section_content

        return IntermediateDoc(
            raw_content=raw_content,
            source_format="jira",
            title=title or "Jira Export",
            sections=sections,
            metadata={"issue_count": len(issues)},
            raw_data=data,
        )

    def map_to_uds(self, intermediate: IntermediateDoc) -> dict[str, Any]:
        requirements: list[dict[str, Any]] = []
        req_id = 1

        for section_key, section_content in intermediate.sections.items():
            parts = section_key.split(": ", 1)
            _issue_key = parts[0] if parts else f"REQ-{req_id}"
            summary = parts[1] if len(parts) > 1 else section_key

            lines = section_content.split("\n")
            for line in lines:
                if "Priority:" in line:
                    p = line.split("Priority:")[1].strip().lower()
                    priority_map = {
                        "highest": "P0", "high": "P1",
                        "medium": "P2", "low": "P3", "lowest": "P3",
                    }
                    _priority = priority_map.get(p, "P2")

            skip_keywords = ["Type:", "Priority:", "Status:"]
            description_lines = [
                ln for ln in lines
                if not any(kw in ln for kw in skip_keywords)
            ]
            description = "\n".join(description_lines).strip()

            requirements.append({
                "id": f"REQ-{req_id}",
                "title": summary,
                "description": description,
                "acceptance_criteria": [],
            })
            req_id += 1

        return {
            "document_type": "PRD",
            "metadata": {
                "id": self.generate_doc_id("PRD", intermediate.title),
                "title": intermediate.title,
                "author": "jira_adapter",
            },
            "requirements": requirements,
        }
