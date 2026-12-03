# -*- coding: utf-8 -*-
from types import SimpleNamespace

from kbrag.rewrite import rewrite_queries


class FakeLLM:
    ready = True

    def __init__(self, queries):
        self.queries = queries

    def chat_json(self, system, user):
        return SimpleNamespace(data={"queries": self.queries}, usage={"total_tokens": 1})


def test_rewrite_dedupes_and_limits():
    llm = FakeLLM(["环境一致性 依赖锁定", "环境一致性 依赖锁定", "Docker Compose 多服务", "短", "查询改写 提升召回"])
    queries, usage = rewrite_queries("怎么避免在我机器上能跑？", llm, limit=2)
    assert queries == ["环境一致性 依赖锁定", "Docker Compose 多服务"]
    assert usage["total_tokens"] == 1


def test_rewrite_drops_original_question():
    llm = FakeLLM(["原问题原样", "换个说法"])
    queries, _ = rewrite_queries("原问题原样", llm)
    assert queries == ["换个说法"]
