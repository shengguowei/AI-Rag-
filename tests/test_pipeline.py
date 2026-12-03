# -*- coding: utf-8 -*-
def test_extractive_answer_has_citations(pipeline):
    result = pipeline.ask("幻觉治理的五道闸门是什么？")
    assert result["mode"] == "extractive"
    assert result["citations"]
    assert all(cite["title_path"] for cite in result["citations"])
    assert result["checks"]["passed"]
    assert result["tone"] == "gentle"
    assert result["speech_text"]


def test_unanswerable_question_abstains(pipeline):
    result = pipeline.ask("明天上海会下雨吗？")
    assert result["mode"] == "abstain"
    assert not result["citations"]
    assert "未找到" in result["answer"]


def test_filters_reduce_results(pipeline):
    result = pipeline.ask("索引怎么调", category="rag", level="实战")
    assert result["mode"] in ("extractive", "abstain")
    assert all(hit["cat"] == "rag" for hit in result["hits"])
    assert all(hit["level"] == "实战" for hit in result["hits"])
