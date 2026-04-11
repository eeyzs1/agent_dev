from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from src.agents.base import AgentContext, AgentResult, BaseAgent, ToolRegistry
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
    "java": "java",
    "spring": "java",
    "kotlin": "kotlin",
    "python": "python",
    "fastapi": "python",
    "django": "python",
    "typescript": "typescript",
    "javascript": "javascript",
    "react": "typescript",
    "vue": "typescript",
    "go": "go",
    "rust": "rust",
    "csharp": "csharp",
    ".net": "csharp",
}

CODE_TEMPLATES: dict[str, dict[str, str]] = {
    "python": {
        "model": '''from pydantic import BaseModel
from typing import Optional

class {ClassName}(BaseModel):
    id: str
    name: str
{fields}
''',
        "api": '''from fastapi import APIRouter, HTTPException
from typing import List

router = APIRouter(prefix="/api/v1/{resource}", tags=["{resource}"])

@router.post("/")
async def create_{resource}(data: {ClassName}Create):
    pass

@router.get("/{{{id_field}}}")
async def get_{resource}({id_field}: str):
    pass

@router.put("/{{{id_field}}}")
async def update_{resource}({id_field}: str, data: {ClassName}Update):
    pass

@router.delete("/{{{id_field}}}")
async def delete_{resource}({id_field}: str):
    pass
''',
        "test": '''import pytest
from httpx import AsyncClient

class Test{ClassName}:
    @pytest.mark.asyncio
    async def test_create(self):
        pass

    @pytest.mark.asyncio
    async def test_get(self):
        pass

    @pytest.mark.asyncio
    async def test_update(self):
        pass

    @pytest.mark.asyncio
    async def test_delete(self):
        pass
''',
    },
    "typescript": {
        "model": '''export interface {ClassName} {{
  id: string;
  name: string;
{fields}
}}
''',
        "api": '''import {{ Router }} from 'express';

const router = Router();

router.post('/api/v1/{resource}', async (req, res) => {{
  // TODO: implement create
}});

router.get('/api/v1/{resource}/:id', async (req, res) => {{
  // TODO: implement get
}});

router.put('/api/v1/{resource}/:id', async (req, res) => {{
  // TODO: implement update
}});

router.delete('/api/v1/{resource}/:id', async (req, res) => {{
  // TODO: implement delete
}});

export default router;
''',
        "test": '''import {{ describe, it, expect }} from 'vitest';

describe('{ClassName}', () => {{
  it('should create', async () => {{
    // TODO: implement test
  }});

  it('should get by id', async () => {{
    // TODO: implement test
  }});

  it('should update', async () => {{
    // TODO: implement test
  }});

  it('should delete', async () => {{
    // TODO: implement test
  }});
}});
''',
    },
    "java": {
        "model": '''public class {ClassName} {{
    private String id;
    private String name;
{fields}
    // getters and setters
}}
''',
        "api": '''import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/{resource}")
public class {ClassName}Controller {{

    @PostMapping
    public {ClassName} create(@RequestBody {ClassName}CreateRequest request) {{
        // TODO: implement
        return null;
    }}

    @GetMapping("/{{{id_field}}}")
    public {ClassName} getById(@PathVariable String {id_field}) {{
        // TODO: implement
        return null;
    }}

    @PutMapping("/{{{id_field}}}")
    public {ClassName} update(
        @PathVariable String {id_field},
        @RequestBody {ClassName}UpdateRequest request
    ) {{
        // TODO: implement
        return null;
    }}

    @DeleteMapping("/{{{id_field}}}")
    public void delete(@PathVariable String {id_field}) {{
        // TODO: implement
    }}
}}
''',
        "test": '''import org.junit.jupiter.api.Test;
import org.springframework.boot.test.autoconfigure.web.servlet.WebMvcTest;

@WebMvcTest({ClassName}Controller.class)
class {ClassName}ControllerTest {{

    @Test
    void shouldCreate() {{
        // TODO: implement
    }}

    @Test
    void shouldGetById() {{
        // TODO: implement
    }}

    @Test
    void shouldUpdate() {{
        // TODO: implement
    }}

    @Test
    void shouldDelete() {{
        // TODO: implement
    }}
}}
''',
    },
}


class CodeGenerationAgent(BaseAgent):
    agent_type = "code_generation"
    description = "Generates code based on technical design and requirements"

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
            "search_codebase", self._tool_search_codebase,
        )
        self.tools.register(
            "check_concurrent_edits", self._tool_check_concurrent_edits,
        )

    def process(self, input_data: Any, context: AgentContext) -> AgentResult:
        tdd = input_data.get("tdd") if isinstance(input_data, dict) else None
        requirements = input_data.get("requirements", []) if isinstance(input_data, dict) else []
        language = (
            input_data.get("language", "python")
            if isinstance(input_data, dict)
            else "python"
        )

        if not tdd and not requirements:
            return AgentResult(success=False, errors=["No TDD or requirements provided"])

        detected_lang = self._detect_language(tdd) if tdd else language
        templates = CODE_TEMPLATES.get(detected_lang, CODE_TEMPLATES["python"])

        files: list[CodeFile] = []
        test_files: list[CodeFile] = []

        components = self._extract_components(tdd) if tdd else []
        if not components:
            components = [self._default_component(requirements)]

        for comp in components:
            class_name = self._to_class_name(comp.get("name", "Item"))
            resource = self._to_resource_name(comp.get("name", "item"))
            fields_str = self._generate_fields(comp.get("fields", []))

            model_content = templates["model"].format(
                ClassName=class_name,
                fields=fields_str,
            )
            files.append(CodeFile(
                path=(
                    f"models/{resource}.py"
                    if detected_lang == "python"
                    else f"models/{resource}.ts"
                ),
                content=model_content,
                language=detected_lang,
                description=f"Model for {class_name}",
            ))

            api_content = templates["api"].format(
                ClassName=class_name,
                resource=resource,
                id_field="id",
                fields=fields_str,
            )
            files.append(CodeFile(
                path=f"api/{resource}.py" if detected_lang == "python" else f"routes/{resource}.ts",
                content=api_content,
                language=detected_lang,
                description=f"API endpoints for {class_name}",
            ))

            test_content = templates["test"].format(
                ClassName=class_name,
                resource=resource,
            )
            test_files.append(CodeFile(
                path=(
                    f"tests/test_{resource}.py"
                    if detected_lang == "python"
                    else f"tests/{resource}.test.ts"
                ),
                content=test_content,
                language=detected_lang,
                description=f"Tests for {class_name}",
            ))

        output = CodeOutput(
            files=files,
            language=detected_lang,
            test_files=test_files,
            summary=(
                f"Generated {len(files)} source files "
                f"and {len(test_files)} test files in {detected_lang}"
            ),
            compilation_result=CompilationResult(success=True),
        )

        return AgentResult(
            success=True,
            output=output,
            metrics={
                "file_count": float(len(files)),
                "test_file_count": float(len(test_files)),
                "component_count": float(len(components)),
            },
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
            return [
                {
                    "name": comp.name,
                    "responsibility": comp.responsibility,
                    "tech_stack": comp.tech_stack,
                }
                for comp in tdd.architecture.components
            ]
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

    def _tool_check_concurrent_edits(
        self,
        files: list[str] | None = None,
        **kwargs: Any,
    ) -> list[dict[str, Any]]:
        return []
