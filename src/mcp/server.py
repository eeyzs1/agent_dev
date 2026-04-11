from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from src.rag.pipeline import DocumentType, KnowledgeDocument, RAGPipeline


class MCPMethod(StrEnum):
    TOOLS_LIST = "tools/list"
    TOOLS_CALL = "tools/call"
    RESOURCES_LIST = "resources/list"
    RESOURCES_READ = "resources/read"
    PROMPTS_LIST = "prompts/list"
    PROMPTS_GET = "prompts/get"
    COMPLETION = "completion/complete"
    SAMPLING = "sampling/createMessage"


@dataclass
class MCPTool:
    name: str = ""
    description: str = ""
    input_schema: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
        }


@dataclass
class MCPResource:
    uri: str = ""
    name: str = ""
    description: str = ""
    mime_type: str = "text/plain"

    def to_dict(self) -> dict[str, Any]:
        return {
            "uri": self.uri,
            "name": self.name,
            "description": self.description,
            "mimeType": self.mime_type,
        }


@dataclass
class MCPPrompt:
    name: str = ""
    description: str = ""
    arguments: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "arguments": self.arguments,
        }


@dataclass
class MCPRequest:
    jsonrpc: str = "2.0"
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    method: str = ""
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class MCPResponse:
    jsonrpc: str = "2.0"
    id: str = ""
    result: Any = None
    error: dict[str, Any] | None = None


class MCPServer:
    def __init__(self, rag_pipeline: RAGPipeline | None = None) -> None:
        self.rag = rag_pipeline or RAGPipeline()
        self._tools: dict[str, MCPTool] = {}
        self._resources: dict[str, MCPResource] = {}
        self._prompts: dict[str, MCPPrompt] = {}
        self._tool_handlers: dict[str, Any] = {}
        self._register_default_tools()
        self._register_default_resources()
        self._register_default_prompts()

    def _register_default_tools(self) -> None:
        self.register_tool(MCPTool(
            name="knowledge_search",
            description="Search the knowledge base for relevant documents",
            input_schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query"},
                    "top_k": {"type": "integer", "description": "Number of results", "default": 5},
                    "doc_type": {"type": "string", "description": "Filter by document type"},
                    "region": {"type": "string", "description": "Filter by region"},
                },
                "required": ["query"],
            },
        ), self._handle_knowledge_search)

        self.register_tool(MCPTool(
            name="knowledge_index",
            description="Index a document into the knowledge base",
            input_schema={
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "content": {"type": "string"},
                    "doc_type": {"type": "string", "default": "wiki"},
                    "region": {"type": "string", "default": "default"},
                },
                "required": ["title", "content"],
            },
        ), self._handle_knowledge_index)

        self.register_tool(MCPTool(
            name="knowledge_stats",
            description="Get knowledge base statistics",
            input_schema={"type": "object", "properties": {}},
        ), self._handle_knowledge_stats)

        self.register_tool(MCPTool(
            name="knowledge_get",
            description="Get a specific document by ID",
            input_schema={
                "type": "object",
                "properties": {
                    "doc_id": {"type": "string", "description": "Document ID"},
                },
                "required": ["doc_id"],
            },
        ), self._handle_knowledge_get)

    def _register_default_resources(self) -> None:
        self.register_resource(MCPResource(
            uri="knowledge://stats",
            name="Knowledge Base Stats",
            description="Statistics about the knowledge base",
            mime_type="application/json",
        ))
        self.register_resource(MCPResource(
            uri="knowledge://recent",
            name="Recent Documents",
            description="Recently indexed documents",
            mime_type="application/json",
        ))

    def _register_default_prompts(self) -> None:
        self.register_prompt(MCPPrompt(
            name="code_review_with_context",
            description="Review code with relevant knowledge base context",
            arguments=[
                {"name": "code", "description": "Code to review", "required": True},
                {"name": "language", "description": "Programming language", "required": False},
            ],
        ))
        self.register_prompt(MCPPrompt(
            name="requirement_analysis_with_context",
            description="Analyze requirements with relevant knowledge base context",
            arguments=[
                {"name": "requirement", "description": "Requirement text", "required": True},
            ],
        ))

    def register_tool(self, tool: MCPTool, handler: Any) -> None:
        self._tools[tool.name] = tool
        self._tool_handlers[tool.name] = handler

    def register_resource(self, resource: MCPResource) -> None:
        self._resources[resource.uri] = resource

    def register_prompt(self, prompt: MCPPrompt) -> None:
        self._prompts[prompt.name] = prompt

    def handle_request(self, request: MCPRequest) -> MCPResponse:
        try:
            if request.method == MCPMethod.TOOLS_LIST:
                return MCPResponse(
                    id=request.id,
                    result={"tools": [t.to_dict() for t in self._tools.values()]},
                )
            elif request.method == MCPMethod.TOOLS_CALL:
                return self._handle_tool_call(request)
            elif request.method == MCPMethod.RESOURCES_LIST:
                return MCPResponse(
                    id=request.id,
                    result={"resources": [r.to_dict() for r in self._resources.values()]},
                )
            elif request.method == MCPMethod.RESOURCES_READ:
                return self._handle_resource_read(request)
            elif request.method == MCPMethod.PROMPTS_LIST:
                return MCPResponse(
                    id=request.id,
                    result={"prompts": [p.to_dict() for p in self._prompts.values()]},
                )
            elif request.method == MCPMethod.PROMPTS_GET:
                return self._handle_prompt_get(request)
            else:
                return MCPResponse(
                    id=request.id,
                    error={"code": -32601, "message": f"Method not found: {request.method}"},
                )
        except Exception as e:
            return MCPResponse(
                id=request.id,
                error={"code": -32603, "message": str(e)},
            )

    def _handle_tool_call(self, request: MCPRequest) -> MCPResponse:
        params = request.params
        tool_name = params.get("name", "")
        arguments = params.get("arguments", {})

        handler = self._tool_handlers.get(tool_name)
        if not handler:
            return MCPResponse(
                id=request.id,
                error={"code": -32602, "message": f"Tool not found: {tool_name}"},
            )

        result = handler(arguments)
        return MCPResponse(id=request.id, result={"content": result})

    def _handle_resource_read(self, request: MCPRequest) -> MCPResponse:
        uri = request.params.get("uri", "")
        if uri == "knowledge://stats":
            stats = self.rag.get_stats()
            stats_data = json.dumps({
                "total_documents": stats.total_documents,
                "documents_by_type": stats.documents_by_type,
                "documents_by_region": stats.documents_by_region,
            })
            return MCPResponse(
                id=request.id,
                result={"contents": [{
                    "uri": uri,
                    "mimeType": "application/json",
                    "text": stats_data,
                }]},
            )
        elif uri == "knowledge://recent":
            docs = self.rag.list_documents(limit=10)
            recent_data = json.dumps([
                {"id": d.id, "title": d.title, "type": d.doc_type.value}
                for d in docs
            ])
            return MCPResponse(
                id=request.id,
                result={"contents": [{
                    "uri": uri,
                    "mimeType": "application/json",
                    "text": recent_data,
                }]},
            )
        return MCPResponse(
            id=request.id,
            error={"code": -32602, "message": f"Resource not found: {uri}"},
        )

    def _handle_prompt_get(self, request: MCPRequest) -> MCPResponse:
        name = request.params.get("name", "")
        prompt = self._prompts.get(name)
        if not prompt:
            return MCPResponse(
                id=request.id,
                error={"code": -32602, "message": f"Prompt not found: {name}"},
            )
        args = request.params.get("arguments", {})
        if name == "code_review_with_context":
            code = args.get("code", "")
            language = args.get("language", "python")
            search_results = self.rag.search(
                f"code review best practices {language}", top_k=3,
            )
            context = "\n".join(
                f"- {r.document.title}: {r.snippet}" for r in search_results
            )
            review_text = (
                f"Review the following {language} code:\n\n"
                f"```\n{code}\n```\n\n"
                f"Relevant context:\n{context}"
            )
            return MCPResponse(id=request.id, result={
                "description": prompt.description,
                "messages": [
                    {"role": "user", "content": {"type": "text", "text": review_text}},
                ],
            })
        elif name == "requirement_analysis_with_context":
            requirement = args.get("requirement", "")
            search_results = self.rag.search(
                f"requirement analysis {requirement}", top_k=3,
            )
            context = "\n".join(
                f"- {r.document.title}: {r.snippet}" for r in search_results
            )
            analysis_text = (
                f"Analyze the following requirement:\n\n"
                f"{requirement}\n\n"
                f"Relevant context:\n{context}"
            )
            return MCPResponse(id=request.id, result={
                "description": prompt.description,
                "messages": [
                    {"role": "user", "content": {"type": "text", "text": analysis_text}},
                ],
            })
        return MCPResponse(
            id=request.id,
            result={"description": prompt.description, "messages": []},
        )

    def _handle_knowledge_search(self, args: dict[str, Any]) -> list[dict[str, Any]]:
        query = args.get("query", "")
        top_k = args.get("top_k", 5)
        doc_type = args.get("doc_type")
        region = args.get("region", "")
        dt = DocumentType(doc_type) if doc_type else None
        results = self.rag.search(query, top_k=top_k, doc_type=dt, region=region)
        return [
            {
                "type": "text",
                "text": (
                    f"Title: {r.document.title}\n"
                    f"Score: {r.score}\n"
                    f"Snippet: {r.snippet}\n"
                    f"Document ID: {r.document.id}"
                ),
            }
            for r in results
        ]

    def _handle_knowledge_index(self, args: dict[str, Any]) -> list[dict[str, Any]]:
        doc = KnowledgeDocument(
            doc_type=DocumentType(args.get("doc_type", "wiki")),
            title=args.get("title", ""),
            content=args.get("content", ""),
            region=args.get("region", "default"),
        )
        doc_id = self.rag.index_document(doc)
        return [{"type": "text", "text": f"Indexed document with ID: {doc_id}"}]

    def _handle_knowledge_stats(self, args: dict[str, Any]) -> list[dict[str, Any]]:
        stats = self.rag.get_stats()
        return [{"type": "text", "text": json.dumps({
            "total_documents": stats.total_documents,
            "documents_by_type": stats.documents_by_type,
            "documents_by_region": stats.documents_by_region,
        })}]

    def _handle_knowledge_get(self, args: dict[str, Any]) -> list[dict[str, Any]]:
        doc_id = args.get("doc_id", "")
        doc = self.rag.get_document(doc_id)
        if doc:
            text = (
                f"Title: {doc.title}\n"
                f"Type: {doc.doc_type.value}\n"
                f"Content:\n{doc.content}"
            )
            return [{"type": "text", "text": text}]
        return [{"type": "text", "text": f"Document not found: {doc_id}"}]
