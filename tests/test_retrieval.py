# -*- coding: utf-8 -*-
def topics(hits):
    return [f"{hit.chunk.cat}/{hit.chunk.topic}" for hit in hits]


def test_hallucination_query_hits_governance(index):
    hits = index.search("幻觉治理的五道闸门是什么？", k=5)
    assert "llm/hallucination-governance" in topics(hits)


def test_pgvector_query_hits_vector_db(index):
    hits = index.search("pgvector 在百万级数据以内够用吗？", k=5)
    assert "rag/vector-db" in topics(hits)


def test_keyword_only_mode_works(index):
    hits = index.search("HNSW M ef", mode="bm25", k=5)
    assert hits
    assert any("index-tuning" in hit.chunk.topic or "milvus" in hit.chunk.topic for hit in hits)


def test_results_are_diverse(index):
    hits = index.search("RAG 怎么切分文档", k=6)
    per_topic = {}
    for hit in hits:
        per_topic[hit.chunk.topic] = per_topic.get(hit.chunk.topic, 0) + 1
    assert max(per_topic.values()) <= 2
