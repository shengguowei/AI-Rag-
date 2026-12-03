# -*- coding: utf-8 -*-
from kbrag.schema import Chunk, Hit
from kbrag.verify import sanitize_payload, verify


def make_hit(text: str) -> Hit:
    return Hit(chunk=Chunk(
        id="a", cat="rag", cat_name="检索增强 RAG", group="g", topic="chunking",
        topic_title="切分", section="参数", section_no=1, anchor="rag-chunking-1",
        type="text", level="进阶", text=text,
    ))


def test_verify_passes_with_valid_citation():
    hit = make_hit("chunk 大小 500~800 字，overlap 10%~20%。")
    result = verify({
        "answer": "建议 chunk 500~800 字，overlap 10%~20% [1]。",
        "quotes": [{"n": 1, "text": "chunk 大小 500~800 字"}],
        "abstain": False,
    }, [hit])
    assert result["passed"]
    assert not result["errors"]
    assert result["stats"]["matched_numbers"] == 4


def test_verify_rejects_number_without_source():
    hit = make_hit("建议 chunk 500~800 字。")
    result = verify({
        "answer": "建议 chunk 1000 字 [1]。",
        "quotes": [],
        "abstain": False,
    }, [hit])
    assert not result["passed"]
    assert any("1000" in error for error in result["errors"])


def test_verify_rejects_rewritten_quote():
    hit = make_hit("建议 chunk 500~800 字。")
    result = verify({
        "answer": "建议按语义切分 [1]。",
        "quotes": [{"n": 1, "text": "建议按段落切分"}],
        "abstain": False,
    }, [hit])
    assert not result["passed"]
    assert any("摘录" in error for error in result["errors"])


def test_verify_accepts_abstain():
    result = verify({
        "answer": "资料中未找到相关信息。",
        "quotes": [],
        "abstain": True,
    }, [make_hit("任意内容")])
    assert result["passed"]


def test_verify_normalizes_table_pipes():
    hit = make_hit("表：治理链路\n| 第 1 道 | 检索 |\n| --- | --- |")
    result = verify({
        "answer": "第一道闸门是检索 [1]。",
        "quotes": [{"n": 1, "text": "第 1 道 检索"}],
        "abstain": False,
    }, [hit])
    assert result["passed"]


def test_uncited_quote_does_not_block():
    hit = make_hit("建议 chunk 500~800 字。")
    result = verify({
        "answer": "建议 500~800 字 [1]。",
        "quotes": [{"n": 2, "text": "这段摘录没有被正文引用"}],
        "abstain": False,
    }, [hit, hit])
    assert result["passed"]
    assert any("未被正文引用" in warning for warning in result["warnings"])


def test_claim_support_counts_supported_sentence():
    hit = make_hit("chunk 大小 500~800 字，overlap 10%~20%。")
    result = verify({
        "answer": "建议 chunk 大小 500~800 字，overlap 10%~20% [1]。",
        "quotes": [],
        "abstain": False,
    }, [hit])
    assert result["stats"]["claims"] >= 1
    assert result["stats"]["supported_claims"] >= 1


def test_claim_support_flags_wrong_segment():
    hit = make_hit("Milvus 用 HNSW 索引，支持标量过滤。")
    result = verify({
        "answer": "建议按标题层级切分文档 [1]。",
        "quotes": [],
        "abstain": False,
    }, [hit])
    assert result["stats"]["claims"] == 1
    assert result["stats"]["supported_claims"] == 0
    assert any("可能引错段落" in warning for warning in result["warnings"])


def test_sanitize_removes_bad_number_and_quote():
    hit = make_hit("RAG 的切分按小节进行。")
    payload = {
        "answer": "2026 年建议直接用 Milvus [1]。RAG 的切分按小节进行 [1]。",
        "quotes": [{"n": 1, "text": "这是改写过的摘录"}],
        "abstain": False,
    }
    fixed, changed = sanitize_payload(payload, [hit])
    assert changed
    assert "2026" not in fixed["answer"]
    assert "按小节" in fixed["answer"]
    assert fixed["quotes"] == []
    assert verify(fixed, [hit])["passed"]
