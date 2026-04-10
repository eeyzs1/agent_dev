from __future__ import annotations

import pytest

from src.rag.pipeline import (
    CrossRegionSync,
    DocumentType,
    KnowledgeDocument,
    RAGPipeline,
    SearchResult,
    SimpleEmbedding,
    cosine_similarity,
)


def _make_doc(
    title: str = "Test Doc",
    content: str = "This is a test document about Python programming",
    doc_type: DocumentType = DocumentType.WIKI,
    region: str = "default",
) -> KnowledgeDocument:
    return KnowledgeDocument(
        doc_type=doc_type,
        title=title,
        content=content,
        region=region,
    )


class TestSimpleEmbedding:
    def test_embedding_dimension(self):
        emb = SimpleEmbedding()
        vec = emb.embed("hello world")
        assert len(vec) == 64

    def test_embedding_not_all_zeros(self):
        emb = SimpleEmbedding()
        vec = emb.embed("hello world")
        assert any(v != 0.0 for v in vec)

    def test_embedding_normalized(self):
        emb = SimpleEmbedding()
        vec = emb.embed("hello world")
        import math
        norm = math.sqrt(sum(v * v for v in vec))
        assert abs(norm - 1.0) < 0.01

    def test_similar_texts_similar_embeddings(self):
        emb = SimpleEmbedding()
        vec1 = emb.embed("Python programming language")
        vec2 = emb.embed("Python programming language tutorial")
        sim = cosine_similarity(vec1, vec2)
        assert sim > 0.5

    def test_different_texts_different_embeddings(self):
        emb = SimpleEmbedding()
        vec1 = emb.embed("Python programming")
        vec2 = emb.embed("cooking recipes")
        sim = cosine_similarity(vec1, vec2)
        assert sim < 0.99

    def test_empty_text(self):
        emb = SimpleEmbedding()
        vec = emb.embed("")
        assert len(vec) == 64

    def test_batch_embedding(self):
        emb = SimpleEmbedding()
        texts = ["hello", "world", "test"]
        vecs = emb.embed_batch(texts)
        assert len(vecs) == 3
        assert all(len(v) == 64 for v in vecs)


class TestCosineSimilarity:
    def test_identical_vectors(self):
        a = [1.0, 0.0, 0.0]
        b = [1.0, 0.0, 0.0]
        assert abs(cosine_similarity(a, b) - 1.0) < 0.001

    def test_orthogonal_vectors(self):
        a = [1.0, 0.0]
        b = [0.0, 1.0]
        assert abs(cosine_similarity(a, b)) < 0.001

    def test_opposite_vectors(self):
        a = [1.0, 0.0]
        b = [-1.0, 0.0]
        assert abs(cosine_similarity(a, b) + 1.0) < 0.001

    def test_empty_vectors(self):
        assert cosine_similarity([], []) == 0.0

    def test_different_length_vectors(self):
        assert cosine_similarity([1.0], [1.0, 2.0]) == 0.0


class TestRAGPipelineIndexing:
    def test_index_single_document(self):
        rag = RAGPipeline()
        doc = _make_doc()
        doc_id = rag.index_document(doc)
        assert doc_id == doc.id
        assert rag.get_document(doc_id) is not None

    def test_index_batch_documents(self):
        rag = RAGPipeline()
        docs = [_make_doc(title=f"Doc {i}", content=f"Content {i}") for i in range(5)]
        ids = rag.index_documents(docs)
        assert len(ids) == 5
        for doc_id in ids:
            assert rag.get_document(doc_id) is not None

    def test_document_has_embedding_after_index(self):
        rag = RAGPipeline()
        doc = _make_doc()
        assert len(doc.embedding) == 0
        rag.index_document(doc)
        assert len(doc.embedding) == 64

    def test_content_hash(self):
        doc1 = _make_doc(content="hello")
        doc2 = _make_doc(content="hello")
        doc3 = _make_doc(content="world")
        assert doc1.content_hash() == doc2.content_hash()
        assert doc1.content_hash() != doc3.content_hash()


class TestRAGPipelineSearch:
    def test_search_returns_results(self):
        rag = RAGPipeline()
        rag.index_document(_make_doc(title="Python Guide", content="Python is a programming language"))
        rag.index_document(_make_doc(title="Java Guide", content="Java is a programming language"))
        results = rag.search("Python programming")
        assert len(results) > 0

    def test_search_ranks_relevant_higher(self):
        rag = RAGPipeline()
        rag.index_document(_make_doc(title="Python Guide", content="Python is a popular programming language for web development"))
        rag.index_document(_make_doc(title="Cooking Guide", content="How to bake a chocolate cake with eggs and flour"))
        results = rag.search("Python programming")
        assert len(results) >= 2
        assert results[0].document.title == "Python Guide"

    def test_search_with_top_k(self):
        rag = RAGPipeline()
        for i in range(10):
            rag.index_document(_make_doc(title=f"Doc {i}", content=f"Document number {i} about programming"))
        results = rag.search("programming", top_k=3)
        assert len(results) <= 3

    def test_search_with_doc_type_filter(self):
        rag = RAGPipeline()
        rag.index_document(_make_doc(title="PRD", content="Product requirements", doc_type=DocumentType.PRD))
        rag.index_document(_make_doc(title="Wiki", content="Programming wiki", doc_type=DocumentType.WIKI))
        results = rag.search("requirements", doc_type=DocumentType.PRD)
        assert all(r.document.doc_type == DocumentType.PRD for r in results)

    def test_search_with_region_filter(self):
        rag = RAGPipeline()
        rag.index_document(_make_doc(title="AP Doc", content="Asia Pacific document", region="ap-east"))
        rag.index_document(_make_doc(title="EU Doc", content="Europe document", region="eu-west"))
        results = rag.search("document", region="ap-east")
        assert all(r.document.region == "ap-east" for r in results)

    def test_search_with_min_score(self):
        rag = RAGPipeline()
        rag.index_document(_make_doc(title="Relevant", content="Python programming language"))
        rag.index_document(_make_doc(title="Irrelevant", content="Cooking recipes for dinner"))
        results = rag.search("Python programming", min_score=0.1)
        assert all(r.score >= 0.1 for r in results)

    def test_search_result_has_snippet(self):
        rag = RAGPipeline()
        rag.index_document(_make_doc(content="This is a long document about Python programming and best practices"))
        results = rag.search("Python programming")
        assert len(results) > 0
        assert results[0].snippet != ""

    def test_search_empty_index(self):
        rag = RAGPipeline()
        results = rag.search("anything")
        assert len(results) == 0


class TestRAGPipelineCRUD:
    def test_get_document(self):
        rag = RAGPipeline()
        doc = _make_doc()
        rag.index_document(doc)
        retrieved = rag.get_document(doc.id)
        assert retrieved is not None
        assert retrieved.title == doc.title

    def test_get_nonexistent_document(self):
        rag = RAGPipeline()
        assert rag.get_document("nonexistent") is None

    def test_delete_document(self):
        rag = RAGPipeline()
        doc = _make_doc()
        rag.index_document(doc)
        assert rag.delete_document(doc.id) is True
        assert rag.get_document(doc.id) is None

    def test_delete_nonexistent_document(self):
        rag = RAGPipeline()
        assert rag.delete_document("nonexistent") is False

    def test_update_document(self):
        rag = RAGPipeline()
        doc = _make_doc(content="original content")
        rag.index_document(doc)
        updated = rag.update_document(doc.id, "updated content")
        assert updated is not None
        assert updated.content == "updated content"
        assert updated.version == 2

    def test_update_nonexistent_document(self):
        rag = RAGPipeline()
        assert rag.update_document("nonexistent", "content") is None

    def test_list_documents(self):
        rag = RAGPipeline()
        for i in range(5):
            rag.index_document(_make_doc(title=f"Doc {i}"))
        docs = rag.list_documents()
        assert len(docs) == 5

    def test_list_documents_with_type_filter(self):
        rag = RAGPipeline()
        rag.index_document(_make_doc(doc_type=DocumentType.PRD))
        rag.index_document(_make_doc(doc_type=DocumentType.WIKI))
        docs = rag.list_documents(doc_type=DocumentType.PRD)
        assert all(d.doc_type == DocumentType.PRD for d in docs)

    def test_list_documents_with_limit(self):
        rag = RAGPipeline()
        for i in range(10):
            rag.index_document(_make_doc(title=f"Doc {i}"))
        docs = rag.list_documents(limit=3)
        assert len(docs) == 3


class TestRAGPipelineStats:
    def test_stats_empty(self):
        rag = RAGPipeline()
        stats = rag.get_stats()
        assert stats.total_documents == 0

    def test_stats_with_documents(self):
        rag = RAGPipeline()
        rag.index_document(_make_doc(doc_type=DocumentType.PRD, region="ap-east"))
        rag.index_document(_make_doc(doc_type=DocumentType.WIKI, region="eu-west"))
        stats = rag.get_stats()
        assert stats.total_documents == 2
        assert stats.documents_by_type.get("prd", 0) == 1
        assert stats.documents_by_region.get("ap-east", 0) == 1

    def test_stats_index_size(self):
        rag = RAGPipeline()
        rag.index_document(_make_doc(content="A" * 100))
        stats = rag.get_stats()
        assert stats.index_size_bytes > 0


class TestCrossRegionSync:
    def test_sync_document_to_regions(self):
        ap_pipeline = RAGPipeline()
        eu_pipeline = RAGPipeline()
        us_pipeline = RAGPipeline()

        sync = CrossRegionSync()
        sync.register_region("ap-east", ap_pipeline)
        sync.register_region("eu-west", eu_pipeline)
        sync.register_region("us-west", us_pipeline)

        doc = _make_doc(title="Shared Doc", content="Shared knowledge", region="ap-east")
        results = sync.sync_document(doc, "ap-east", ["eu-west", "us-west"])
        assert results["eu-west"] is True
        assert results["us-west"] is True

        eu_doc = eu_pipeline.get_document(doc.id)
        assert eu_doc is not None
        assert eu_doc.region == "eu-west"
        assert eu_doc.metadata.get("source_region") == "ap-east"

    def test_sync_to_unknown_region(self):
        sync = CrossRegionSync()
        sync.register_region("ap-east", RAGPipeline())
        doc = _make_doc()
        results = sync.sync_document(doc, "ap-east", ["unknown-region"])
        assert results["unknown-region"] is False

    def test_sync_log(self):
        sync = CrossRegionSync()
        sync.register_region("ap-east", RAGPipeline())
        sync.register_region("eu-west", RAGPipeline())
        doc = _make_doc()
        sync.sync_document(doc, "ap-east", ["eu-west"])
        log = sync.get_sync_log()
        assert len(log) == 1
        assert log[0]["doc_id"] == doc.id
