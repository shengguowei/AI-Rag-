# -*- coding: utf-8 -*-
from kbrag.text import plain, short_title, split_text


def test_short_title_dedupes_adjacent_parts():
    assert short_title("A › A › B") == "A › B"
    assert short_title("分类 › 条目 › 小节") == "分类 › 条目 › 小节"


def test_split_text_respects_limit():
    text = "第一段。" * 200
    parts = split_text(text, max_chars=460, overlap=60)
    assert parts
    assert all(len(part) <= 460 for part in parts)
    assert "第一段" in parts[0]


def test_plain_strips_tables_and_code():
    source = "表：治理链路\n| 闸门 | 动作 |\n| --- | --- |\n| 第 1 道 | 检索 |"
    assert "|" not in plain(source)
    assert "治理链路" in plain(source)
