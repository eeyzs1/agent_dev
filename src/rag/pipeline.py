from __future__ import annotations

import hashlib
import math
import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class DocumentType(StrEnum):
    PRD = "prd"
    TDD = "tdd"
    TCD = "tcd"
    CODE = "code"
    WIKI = "wiki"
    BEST_PRACTICE = "best_practice"
    INCIDENT = "incident"


@dataclass
class KnowledgeDocument:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    doc_type: DocumentType = DocumentType.WIKI
    title: str = ""
    content: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    embedding: list[float] = field(default_factory=list)
    region: str = "default"
    version: int = 1
    created_at: float = 0.0
    updated_at: float = 0.0

    def content_hash(self) -> str:
        return hashlib.sha256(self.content.encode()).hexdigest()[:16]


@dataclass
class SearchResult:
    document: KnowledgeDocument
    score: float = 0.0
    snippet: str = ""


@dataclass
class IndexStats:
    total_documents: int = 0
    documents_by_type: dict[str, int] = field(default_factory=dict)
    documents_by_region: dict[str, int] = field(default_factory=dict)
    index_size_bytes: int = 0


class SimpleEmbedding:
    def embed(self, text: str) -> list[float]:
        words = text.lower().split()
        if not words:
            return [0.0] * 64
        embedding = [0.0] * 64
        for i, word in enumerate(words):
            for j, ch in enumerate(word[:8]):
                idx = (i * 8 + j) % 64
                embedding[idx] += ord(ch) / 1000.0
        norm = math.sqrt(sum(x * x for x in embedding))
        if norm > 0:
            embedding = [x / norm for x in embedding]
        return embedding

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        return [self.embed(t) for t in texts]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


class RAGPipeline:
    def __init__(self, embedding: SimpleEmbedding | None = None) -> None:
        self.embedding = embedding or SimpleEmbedding()
        self._documents: dict[str, KnowledgeDocument] = {}
        self._index: dict[str, list[float]] = {}
        self._content_index: dict[str, dict[str, list[int]]] = {}

    def index_document(self, doc: KnowledgeDocument) -> str:
        if not doc.embedding:
            doc.embedding = self.embedding.embed(doc.content)
        self._documents[doc.id] = doc
        self._index[doc.id] = doc.embedding
        self._build_content_index(doc)
        return doc.id

    def index_documents(self, docs: list[KnowledgeDocument]) -> list[str]:
        texts = [d.content for d in docs]
        embeddings = self.embedding.embed_batch(texts)
        for doc, emb in zip(docs, embeddings, strict=False):
            doc.embedding = emb
            self._documents[doc.id] = doc
            self._index[doc.id] = doc.embedding
            self._build_content_index(doc)
        return [d.id for d in docs]

    def _build_content_index(self, doc: KnowledgeDocument) -> None:
        words = doc.content.lower().split()
        for pos, word in enumerate(words):
            if word not in self._content_index:
                self._content_index[word] = {}
            if doc.id not in self._content_index[word]:
                self._content_index[word][doc.id] = []
            self._content_index[word][doc.id].append(pos)

    def search(
        self,
        query: str,
        top_k: int = 5,
        doc_type: DocumentType | None = None,
        region: str = "",
        min_score: float = 0.0,
    ) -> list[SearchResult]:
        query_embedding = self.embedding.embed(query)
        results: list[SearchResult] = []

        query_words = set(query.lower().split())
        keyword_scores: dict[str, float] = {}
        for word in query_words:
            if word in self._content_index:
                for doc_id, positions in self._content_index[word].items():
                    keyword_scores[doc_id] = keyword_scores.get(doc_id, 0.0) + len(positions)

        max_keyword = max(keyword_scores.values()) if keyword_scores else 1.0

        for doc_id, doc_embedding in self._index.items():
            doc = self._documents.get(doc_id)
            if not doc:
                continue
            if doc_type and doc.doc_type != doc_type:
                continue
            if region and doc.region != region:
                continue

            semantic_score = cosine_similarity(query_embedding, doc_embedding)
            keyword_score = (
                keyword_scores.get(doc_id, 0.0) / max_keyword
                if max_keyword > 0
                else 0.0
            )
            combined_score = 0.6 * semantic_score + 0.4 * keyword_score

            if combined_score >= min_score:
                snippet = self._extract_snippet(doc.content, query)
                results.append(SearchResult(
                    document=doc,
                    score=round(combined_score, 4),
                    snippet=snippet,
                ))

        results.sort(key=lambda r: r.score, reverse=True)
        return results[:top_k]

    def _extract_snippet(self, content: str, query: str, max_length: int = 200) -> str:
        query_lower = query.lower()
        content_lower = content.lower()
        pos = content_lower.find(query_lower)
        if pos < 0:
            for word in query_lower.split():
                pos = content_lower.find(word)
                if pos >= 0:
                    break
        if pos < 0:
            return content[:max_length]
        start = max(0, pos - 50)
        end = min(len(content), pos + max_length)
        snippet = content[start:end]
        if start > 0:
            snippet = "..." + snippet
        if end < len(content):
            snippet = snippet + "..."
        return snippet

    def get_document(self, doc_id: str) -> KnowledgeDocument | None:
        return self._documents.get(doc_id)

    def delete_document(self, doc_id: str) -> bool:
        if doc_id in self._documents:
            self._documents.pop(doc_id)
            self._index.pop(doc_id, None)
            words_to_remove: list[str] = []
            for word, doc_positions in self._content_index.items():
                if doc_id in doc_positions:
                    del doc_positions[doc_id]
                if not doc_positions:
                    words_to_remove.append(word)
            for word in words_to_remove:
                del self._content_index[word]
            return True
        return False

    def update_document(self, doc_id: str, content: str) -> KnowledgeDocument | None:
        doc = self._documents.get(doc_id)
        if not doc:
            return None
        old_content = doc.content
        doc.content = content
        doc.embedding = self.embedding.embed(content)
        doc.version += 1
        self._index[doc_id] = doc.embedding
        self._rebuild_content_index_for_doc(doc_id, old_content, doc)
        return doc

    def _rebuild_content_index_for_doc(
        self, doc_id: str, old_content: str, doc: KnowledgeDocument,
    ) -> None:
        old_words = set(old_content.lower().split())
        for word in old_words:
            if word in self._content_index and doc_id in self._content_index[word]:
                del self._content_index[word][doc_id]
                if not self._content_index[word]:
                    del self._content_index[word]
        self._build_content_index(doc)

    def get_stats(self) -> IndexStats:
        by_type: dict[str, int] = {}
        by_region: dict[str, int] = {}
        total_bytes = 0
        for doc in self._documents.values():
            by_type[doc.doc_type.value] = by_type.get(doc.doc_type.value, 0) + 1
            by_region[doc.region] = by_region.get(doc.region, 0) + 1
            total_bytes += len(doc.content.encode())
        return IndexStats(
            total_documents=len(self._documents),
            documents_by_type=by_type,
            documents_by_region=by_region,
            index_size_bytes=total_bytes,
        )

    def list_documents(
        self,
        doc_type: DocumentType | None = None,
        region: str = "",
        limit: int = 100,
    ) -> list[KnowledgeDocument]:
        docs = list(self._documents.values())
        if doc_type:
            docs = [d for d in docs if d.doc_type == doc_type]
        if region:
            docs = [d for d in docs if d.region == region]
        return docs[:limit]


class CrossRegionSync:
    def __init__(self) -> None:
        self._regions: dict[str, RAGPipeline] = {}
        self._sync_log: list[dict[str, Any]] = []

    def register_region(self, region: str, pipeline: RAGPipeline) -> None:
        self._regions[region] = pipeline

    def sync_document(
        self,
        doc: KnowledgeDocument,
        source_region: str,
        target_regions: list[str],
    ) -> dict[str, bool]:
        results = {}
        for target in target_regions:
            pipeline = self._regions.get(target)
            if pipeline:
                target_doc = KnowledgeDocument(
                    id=doc.id,
                    doc_type=doc.doc_type,
                    title=doc.title,
                    content=doc.content,
                    metadata={**doc.metadata, "source_region": source_region},
                    region=target,
                    version=doc.version,
                )
                pipeline.index_document(target_doc)
                results[target] = True
            else:
                results[target] = False

        self._sync_log.append({
            "doc_id": doc.id,
            "source": source_region,
            "targets": target_regions,
            "results": results,
        })
        return results

    def get_sync_log(self) -> list[dict[str, Any]]:
        return list(self._sync_log)
