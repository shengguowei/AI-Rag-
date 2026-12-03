# -*- coding: utf-8 -*-
def test_chunk_count_and_fields(chunks):
    assert len(chunks) >= 4000
    required = {"id", "cat", "topic", "title_path", "section", "type", "text", "anchor"}
    for chunk in chunks[:200]:
        assert required <= set(chunk)
        assert chunk["text"].strip()
        assert chunk["title_path"].strip()


def test_chunk_ids_unique(chunks):
    ids = [chunk["id"] for chunk in chunks]
    assert len(ids) == len(set(ids))


def test_structured_types_present(chunks):
    types = {chunk["type"] for chunk in chunks}
    assert {"text", "table", "code", "term", "callout"} <= types
    assert sum(1 for chunk in chunks if chunk["type"] == "term") >= 400
    assert sum(1 for chunk in chunks if chunk["type"] == "code") >= 700
