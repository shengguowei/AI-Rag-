# -*- coding: utf-8 -*-
from kbrag.prompt import build_user
from kbrag.schema import Chunk, Hit


def make_hit(index: int) -> Hit:
    return Hit(chunk=Chunk(
        id=str(index), cat="rag", cat_name="检索增强 RAG", group="g",
        topic="chunking", topic_title="切分", section="参数",
        section_no=index, anchor="", type="text", level="进阶",
        text=f"第 {index} 段资料内容",
    ))


def test_user_prompt_states_citation_range():
    prompt = build_user("切分怎么调？", [make_hit(1), make_hit(2), make_hit(3)])
    assert "资料共 3 段" in prompt
    assert "[1]~[3]" in prompt
    assert "不要引用不存在的编号" in prompt
