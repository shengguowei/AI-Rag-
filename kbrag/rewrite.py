"""查询改写：仅在首次检索低置信时触发，避免每条问题都多一次模型调用。"""
from __future__ import annotations

from .llm import LLM, LLMError

SYSTEM = """你是知识库检索的查询改写器。把用户问题改写成 1~3 条适合检索的中文查询。
要求：
1. 补全指代、缩写、口语说法，换成知识库更可能使用的术语；补上最可能的技术名或产品名。
2. 不要回答问题，不要解释，不要写「资料」「本文」。
3. 每条 5~30 个汉字，保留原问题里的专名（产品名、协议名、版本号）。
4. 只输出 JSON：{"queries":["...","..."]}

示例：
- 「怎么用一条命令管多个服务」→ {"queries":["Docker Compose 多服务编排"]}
- 「前后端放一个仓库还是拆开」→ {"queries":["monorepo 与多仓库选型"]}
- 「我说话随意，搜东西搜不到」→ {"queries":["查询改写 提升检索召回"]}"""


def rewrite_queries(question: str, llm: LLM, *, limit: int = 3) -> tuple[list[str], dict]:
    if not llm.ready:
        return [], {}
    try:
        result = llm.chat_json(SYSTEM, question)
    except LLMError:
        return [], {}
    raw = result.data.get("queries") if isinstance(result.data, dict) else None
    if not isinstance(raw, list):
        return [], result.usage
    queries: list[str] = []
    seen = {question.strip()}
    for item in raw:
        query = str(item).strip()
        if not query or query in seen or not 4 <= len(query) <= 60:
            continue
        seen.add(query)
        queries.append(query)
        if len(queries) >= limit:
            break
    return queries, result.usage
