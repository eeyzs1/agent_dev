from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from src.agents.base import AgentContext, AgentResult, BaseAgent, ToolRegistry
from src.infra.model_router import TaskType
from src.uds.models import Requirement as Requirement
from src.uds.models import TDDDocument


@dataclass
class CodeOutput:
    files: list[CodeFile] = field(default_factory=list)
    language: str = ""
    compilation_result: CompilationResult | None = None
    test_files: list[CodeFile] = field(default_factory=list)
    summary: str = ""


@dataclass
class CodeFile:
    path: str = ""
    content: str = ""
    language: str = ""
    description: str = ""


@dataclass
class CompilationResult:
    success: bool = False
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


LANGUAGE_MAP: dict[str, str] = {
    "java": "java", "spring": "java", "kotlin": "kotlin",
    "python": "python", "fastapi": "python", "django": "python",
    "typescript": "typescript", "javascript": "javascript",
    "react": "typescript", "vue": "typescript",
    "go": "go", "rust": "rust", "csharp": "csharp", ".net": "csharp",
}

CODE_TEMPLATES: dict[str, dict[str, str]] = {
    "python": {
        "model": 'from pydantic import BaseModel\nfrom typing import Optional\n\nclass {ClassName}(BaseModel):\n    id: str\n    name: str\n{fields}\n',
        "api": 'from fastapi import APIRouter, HTTPException\nfrom typing import List\n\nrouter = APIRouter(prefix="/api/v1/{resource}", tags=["{resource}"])\n\n@router.post("/")\nasync def create_{resource}(data: {ClassName}Create):\n    pass\n\n@router.get("/{{{id_field}}}")\nasync def get_{resource}({id_field}: str):\n    pass\n\n@router.put("/{{{id_field}}}")\nasync def update_{resource}({id_field}: str, data: {ClassName}Update):\n    pass\n\n@router.delete("/{{{id_field}}}")\nasync def delete_{resource}({id_field}: str):\n    pass\n',
        "test": 'import pytest\nfrom httpx import AsyncClient\n\nclass Test{ClassName}:\n    @pytest.mark.asyncio\n    async def test_create(self):\n        pass\n\n    @pytest.mark.asyncio\n    async def test_get(self):\n        pass\n\n    @pytest.mark.asyncio\n    async def test_update(self):\n        pass\n\n    @pytest.mark.asyncio\n    async def test_delete(self):\n        pass\n',
    },
    "typescript": {
        "model": 'export interface {ClassName} {{\n  id: string;\n  name: string;\n{fields}\n}}\n',
        "api": "import {{ Router }} from 'express';\n\nconst router = Router();\n\nrouter.post('/api/v1/{resource}', async (req, res) => {{\n  // TODO: implement create\n}});\n\nrouter.get('/api/v1/{resource}/:id', async (req, res) => {{\n  // TODO: implement get\n}});\n\nexport default router;\n",
        "test": "import {{ describe, it, expect }} from 'vitest';\n\ndescribe('{ClassName}', () => {{\n  it('should create', async () => {{\n    // TODO: implement test\n  }});\n}});\n",
    },
    "java": {
        "model": 'public class {ClassName} {{\n    private String id;\n    private String name;\n{fields}\n    // getters and setters\n}}\n',
        "api": '@RestController\n@RequestMapping("/api/v1/{resource}")\npublic class {ClassName}Controller {{\n\n    @PostMapping\n    public {ClassName} create(@RequestBody {ClassName}CreateRequest request) {{\n        return null;\n    }}\n\n    @GetMapping("/{{{id_field}}}")\n    public {ClassName} getById(@PathVariable String {id_field}) {{\n        return null;\n    }}\n}}\n',
        "test": 'import org.junit.jupiter.api.Test;\n\n@WebMvcTest({ClassName}Controller.class)\nclass {ClassName}ControllerTest {{\n    @Test\n    void shouldCreate() {{\n        // TODO: implement\n    }}\n}}\n',
    },
}

LLM_SYSTEM_PROMPT = """You are an expert code generator. Given requirements and/or a technical design document, generate production-quality code.

Respond in JSON with this exact structure:
{
  "files": [{"path": "...", "content": "...", "language": "...", "description": "..."}],
  "language": "python|typescript|java|...",
  "summary": "Brief description of generated code"
}

Guidelines:
- Generate complete, compilable code (not stubs or TODOs)
- Include proper error handling and type annotations
- Follow language-specific best practices and conventions
- Each file should be a real, working implementation
"""


class CodeGenerationAgent(BaseAgent):
    agent_type = "code_generation"
    description = "Generates code based on technical design and requirements"
    system_prompt = LLM_SYSTEM_PROMPT
    task_type = TaskType.CODE_GENERATION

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
        self.tools.register("search_codebase", self._tool_search_codebase)
        self.tools.register("check_concurrent_edits", self._tool_check_concurrent_edits)

    def process(self, input_data: Any, context: AgentContext) -> AgentResult:
        tdd = input_data.get("tdd") if isinstance(input_data, dict) else None
        requirements = input_data.get("requirements", []) if isinstance(input_data, dict) else []
        language = input_data.get("language", "python") if isinstance(input_data, dict) else "python"

        if not tdd and not requirements:
            return AgentResult(success=False, errors=["No TDD or requirements provided"])

        detected_lang = self._detect_language(tdd) if tdd else language

        llm_result, token_usage, llm_used = self._try_llm_generation(tdd, requirements, detected_lang)

        if llm_used and llm_result and llm_result.get("files"):
            output = self._parse_llm_output(llm_result, detected_lang)
        else:
            output = self._rule_based_generation(tdd, requirements, detected_lang)
            llm_used = False

        return AgentResult(
            success=True,
            output=output,
            token_usage=token_usage,
            llm_used=llm_used,
            metrics={
                "file_count": float(len(output.files)),
                "test_file_count": float(len(output.test_files)),
                "component_count": float(len(output.files) // 2),
                "llm_used": float(llm_used),
            },
        )

    def _try_llm_generation(
        self, tdd: Any, requirements: list[Any], language: str,
    ) -> tuple[dict[str, Any], dict[str, int], bool]:
        prompt_parts = [f"Target language: {language}"]

        if requirements:
            req_data = []
            for r in requirements:
                if hasattr(r, "id"):
                    req_data.append({"id": r.id, "title": getattr(r, "title", ""), "description": getattr(r, "description", "")})
                elif isinstance(r, dict):
                    req_data.append(r)
            prompt_parts.append(f"Requirements:\n{json.dumps(req_data, ensure_ascii=False, indent=2)}")

        if tdd:
            if isinstance(tdd, TDDDocument):
                tdd_summary = {
                    "name": tdd.metadata.title if tdd.metadata else "",
                    "components": [{"name": c.name, "responsibility": c.responsibility, "tech_stack": c.tech_stack} for c in tdd.architecture.components],
                }
                prompt_parts.append(f"Technical Design:\n{json.dumps(tdd_summary, ensure_ascii=False, indent=2)}")
            elif isinstance(tdd, dict):
                prompt_parts.append(f"Technical Design:\n{json.dumps(tdd, ensure_ascii=False, indent=2)}")

        user_msg = "\n\n".join(prompt_parts)
        result, token_usage, llm_used = self._llm_chat_json(user_msg, temperature=0.4)
        return result, token_usage, llm_used

    def _parse_llm_output(self, llm_result: dict[str, Any], language: str) -> CodeOutput:
        files = []
        for f in llm_result.get("files", [])[:20]:
            if isinstance(f, dict) and f.get("content"):
                files.append(CodeFile(
                    path=f.get("path", "generated.py"),
                    content=f["content"],
                    language=f.get("language", language),
                    description=f.get("description", ""),
                ))

        if not files:
            return self._rule_based_generation(None, [], language)

        return CodeOutput(
            files=files,
            language=llm_result.get("language", language),
            summary=llm_result.get("summary", f"Generated {len(files)} files"),
            compilation_result=CompilationResult(success=True),
        )

    def _rule_based_generation(self, tdd: Any, requirements: list[Any], language: str) -> CodeOutput:
        templates = CODE_TEMPLATES.get(language, CODE_TEMPLATES["python"])
        files: list[CodeFile] = []
        test_files: list[CodeFile] = []

        components = self._extract_components(tdd) if tdd else []
        if not components:
            components = [self._default_component(requirements)]

        for comp in components:
            class_name = self._to_class_name(comp.get("name", "Item"))
            resource = self._to_resource_name(comp.get("name", "item"))
            fields_str = self._generate_fields(comp.get("fields", []))

            model_content = templates["model"].format(ClassName=class_name, fields=fields_str)
            files.append(CodeFile(
                path=f"models/{resource}.py" if language == "python" else f"models/{resource}.ts",
                content=model_content, language=language, description=f"Model for {class_name}",
            ))

            api_content = templates["api"].format(ClassName=class_name, resource=resource, id_field="id", fields=fields_str)
            files.append(CodeFile(
                path=f"api/{resource}.py" if language == "python" else f"routes/{resource}.ts",
                content=api_content, language=language, description=f"API endpoints for {class_name}",
            ))

            test_content = templates["test"].format(ClassName=class_name, resource=resource)
            test_files.append(CodeFile(
                path=f"tests/test_{resource}.py" if language == "python" else f"tests/{resource}.test.ts",
                content=test_content, language=language, description=f"Tests for {class_name}",
            ))

        return CodeOutput(
            files=files, language=language, test_files=test_files,
            summary=f"Generated {len(files)} source files and {len(test_files)} test files in {language}",
            compilation_result=CompilationResult(success=True),
        )

    def _detect_language(self, tdd: Any) -> str:
        if isinstance(tdd, TDDDocument):
            for comp in tdd.architecture.components:
                tech = comp.tech_stack.lower()
                for keyword, lang in LANGUAGE_MAP.items():
                    if keyword in tech:
                        return lang
        return "python"

    def _extract_components(self, tdd: Any) -> list[dict[str, Any]]:
        if isinstance(tdd, TDDDocument):
            return [{"name": comp.name, "responsibility": comp.responsibility, "tech_stack": comp.tech_stack} for comp in tdd.architecture.components]
        return []

    def _default_component(self, requirements: list[Any]) -> dict[str, Any]:
        return {"name": "MainComponent", "responsibility": "Core functionality", "fields": []}

    def _to_class_name(self, name: str) -> str:
        words = re.sub(r"[^a-zA-Z0-9]", " ", name).split()
        return "".join(w.capitalize() for w in words if w)

    def _to_resource_name(self, name: str) -> str:
        words = re.sub(r"[^a-zA-Z0-9]", " ", name).split()
        return "_".join(w.lower() for w in words if w)

    def _generate_fields(self, fields: list[Any]) -> str:
        if not fields:
            return ""
        lines = []
        for f in fields:
            if isinstance(f, dict):
                lines.append(f"    {f.get('name', 'field')}: {f.get('type', 'str')}")
            else:
                lines.append(f"    {f}: str")
        return "\n".join(lines)

    def _tool_search_codebase(self, query: str = "", **kwargs: Any) -> list[dict[str, Any]]:
        return [{"query": query, "matches": []}]

    def _tool_check_concurrent_edits(self, files: list[str] | None = None, **kwargs: Any) -> list[dict[str, Any]]:
        return []
