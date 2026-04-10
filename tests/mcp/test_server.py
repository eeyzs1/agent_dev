from __future__ import annotations

import pytest

from src.mcp.server import (
    MCPMethod,
    MCPPrompt,
    MCPRequest,
    MCPResource,
    MCPResponse,
    MCPServer,
    MCPTool,
)
from src.rag.pipeline import DocumentType, KnowledgeDocument, RAGPipeline


class TestMCPServerToolsList:
    def test_list_tools(self):
        server = MCPServer()
        request = MCPRequest(method=MCPMethod.TOOLS_LIST)
        response = server.handle_request(request)
        assert response.error is None
        assert "tools" in response.result
        tools = response.result["tools"]
        assert len(tools) >= 4
        tool_names = [t["name"] for t in tools]
        assert "knowledge_search" in tool_names
        assert "knowledge_index" in tool_names
        assert "knowledge_stats" in tool_names
        assert "knowledge_get" in tool_names

    def test_tool_has_schema(self):
        server = MCPServer()
        request = MCPRequest(method=MCPMethod.TOOLS_LIST)
        response = server.handle_request(request)
        tools = response.result["tools"]
        search_tool = [t for t in tools if t["name"] == "knowledge_search"][0]
        assert "inputSchema" in search_tool
        assert "properties" in search_tool["inputSchema"]


class TestMCPServerToolCall:
    def test_knowledge_index_and_search(self):
        server = MCPServer()
        index_req = MCPRequest(
            method=MCPMethod.TOOLS_CALL,
            params={
                "name": "knowledge_index",
                "arguments": {
                    "title": "Python Best Practices",
                    "content": "Use type hints and docstrings in Python code",
                    "doc_type": "best_practice",
                },
            },
        )
        index_resp = server.handle_request(index_req)
        assert index_resp.error is None
        assert "Indexed" in index_resp.result["content"][0]["text"]

        search_req = MCPRequest(
            method=MCPMethod.TOOLS_CALL,
            params={
                "name": "knowledge_search",
                "arguments": {"query": "Python best practices"},
            },
        )
        search_resp = server.handle_request(search_req)
        assert search_resp.error is None
        results = search_resp.result["content"]
        assert len(results) > 0

    def test_knowledge_stats(self):
        server = MCPServer()
        server.rag.index_document(KnowledgeDocument(
            title="Test", content="Test content", doc_type=DocumentType.WIKI,
        ))
        req = MCPRequest(
            method=MCPMethod.TOOLS_CALL,
            params={"name": "knowledge_stats", "arguments": {}},
        )
        resp = server.handle_request(req)
        assert resp.error is None
        assert "total_documents" in resp.result["content"][0]["text"]

    def test_knowledge_get(self):
        server = MCPServer()
        doc = KnowledgeDocument(title="Test", content="Test content")
        server.rag.index_document(doc)
        req = MCPRequest(
            method=MCPMethod.TOOLS_CALL,
            params={"name": "knowledge_get", "arguments": {"doc_id": doc.id}},
        )
        resp = server.handle_request(req)
        assert resp.error is None
        assert "Test" in resp.result["content"][0]["text"]

    def test_knowledge_get_not_found(self):
        server = MCPServer()
        req = MCPRequest(
            method=MCPMethod.TOOLS_CALL,
            params={"name": "knowledge_get", "arguments": {"doc_id": "nonexistent"}},
        )
        resp = server.handle_request(req)
        assert resp.error is None
        assert "not found" in resp.result["content"][0]["text"]

    def test_unknown_tool(self):
        server = MCPServer()
        req = MCPRequest(
            method=MCPMethod.TOOLS_CALL,
            params={"name": "nonexistent_tool", "arguments": {}},
        )
        resp = server.handle_request(req)
        assert resp.error is not None
        assert "Tool not found" in resp.error["message"]


class TestMCPServerResources:
    def test_list_resources(self):
        server = MCPServer()
        req = MCPRequest(method=MCPMethod.RESOURCES_LIST)
        resp = server.handle_request(req)
        assert resp.error is None
        resources = resp.result["resources"]
        assert len(resources) >= 2
        uris = [r["uri"] for r in resources]
        assert "knowledge://stats" in uris
        assert "knowledge://recent" in uris

    def test_read_stats_resource(self):
        server = MCPServer()
        req = MCPRequest(
            method=MCPMethod.RESOURCES_READ,
            params={"uri": "knowledge://stats"},
        )
        resp = server.handle_request(req)
        assert resp.error is None
        assert "contents" in resp.result

    def test_read_recent_resource(self):
        server = MCPServer()
        server.rag.index_document(KnowledgeDocument(title="Recent", content="Content"))
        req = MCPRequest(
            method=MCPMethod.RESOURCES_READ,
            params={"uri": "knowledge://recent"},
        )
        resp = server.handle_request(req)
        assert resp.error is None
        assert "contents" in resp.result

    def test_read_unknown_resource(self):
        server = MCPServer()
        req = MCPRequest(
            method=MCPMethod.RESOURCES_READ,
            params={"uri": "knowledge://unknown"},
        )
        resp = server.handle_request(req)
        assert resp.error is not None


class TestMCPServerPrompts:
    def test_list_prompts(self):
        server = MCPServer()
        req = MCPRequest(method=MCPMethod.PROMPTS_LIST)
        resp = server.handle_request(req)
        assert resp.error is None
        prompts = resp.result["prompts"]
        assert len(prompts) >= 2
        names = [p["name"] for p in prompts]
        assert "code_review_with_context" in names
        assert "requirement_analysis_with_context" in names

    def test_get_code_review_prompt(self):
        server = MCPServer()
        server.rag.index_document(KnowledgeDocument(
            title="Code Review Guide",
            content="Always check for security issues in code review",
            doc_type=DocumentType.BEST_PRACTICE,
        ))
        req = MCPRequest(
            method=MCPMethod.PROMPTS_GET,
            params={
                "name": "code_review_with_context",
                "arguments": {"code": "def login(password): return True", "language": "python"},
            },
        )
        resp = server.handle_request(req)
        assert resp.error is None
        messages = resp.result["messages"]
        assert len(messages) > 0
        assert "login" in messages[0]["content"]["text"]

    def test_get_requirement_analysis_prompt(self):
        server = MCPServer()
        server.rag.index_document(KnowledgeDocument(
            title="Requirement Guide",
            content="Requirements should be specific and measurable",
            doc_type=DocumentType.BEST_PRACTICE,
        ))
        req = MCPRequest(
            method=MCPMethod.PROMPTS_GET,
            params={
                "name": "requirement_analysis_with_context",
                "arguments": {"requirement": "Users should be able to log in"},
            },
        )
        resp = server.handle_request(req)
        assert resp.error is None
        messages = resp.result["messages"]
        assert len(messages) > 0

    def test_get_unknown_prompt(self):
        server = MCPServer()
        req = MCPRequest(
            method=MCPMethod.PROMPTS_GET,
            params={"name": "unknown_prompt"},
        )
        resp = server.handle_request(req)
        assert resp.error is not None


class TestMCPServerErrorHandling:
    def test_unknown_method(self):
        server = MCPServer()
        req = MCPRequest(method="custom/unknown")
        resp = server.handle_request(req)
        assert resp.error is not None
        assert "Method not found" in resp.error["message"]

    def test_request_has_jsonrpc_version(self):
        server = MCPServer()
        req = MCPRequest(method=MCPMethod.TOOLS_LIST)
        resp = server.handle_request(req)
        assert resp.jsonrpc == "2.0"

    def test_response_has_request_id(self):
        server = MCPServer()
        req = MCPRequest(method=MCPMethod.TOOLS_LIST)
        resp = server.handle_request(req)
        assert resp.id == req.id


class TestMCPServerCustomTools:
    def test_register_custom_tool(self):
        server = MCPServer()
        custom_tool = MCPTool(
            name="custom_search",
            description="Custom search tool",
            input_schema={"type": "object", "properties": {"query": {"type": "string"}}},
        )

        def custom_handler(args: dict) -> list[dict]:
            return [{"type": "text", "text": f"Custom result for: {args.get('query', '')}"}]

        server.register_tool(custom_tool, custom_handler)

        req = MCPRequest(
            method=MCPMethod.TOOLS_CALL,
            params={"name": "custom_search", "arguments": {"query": "test"}},
        )
        resp = server.handle_request(req)
        assert resp.error is None
        assert "Custom result" in resp.result["content"][0]["text"]

    def test_custom_tool_appears_in_list(self):
        server = MCPServer()
        server.register_tool(
            MCPTool(name="my_tool", description="My tool"),
            lambda args: [],
        )
        req = MCPRequest(method=MCPMethod.TOOLS_LIST)
        resp = server.handle_request(req)
        names = [t["name"] for t in resp.result["tools"]]
        assert "my_tool" in names


class TestMCPServerWithInjectedRAG:
    def test_server_with_custom_rag(self):
        rag = RAGPipeline()
        rag.index_document(KnowledgeDocument(
            title="Pre-loaded",
            content="This document was pre-loaded",
            doc_type=DocumentType.WIKI,
        ))
        server = MCPServer(rag_pipeline=rag)
        req = MCPRequest(
            method=MCPMethod.TOOLS_CALL,
            params={"name": "knowledge_search", "arguments": {"query": "pre-loaded"}},
        )
        resp = server.handle_request(req)
        assert resp.error is None
        assert len(resp.result["content"]) > 0
