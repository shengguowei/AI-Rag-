"""提示词契约：把「不要编造」变成可执行、可校验的规则。"""
from __future__ import annotations

from .schema import Hit

SYSTEM = """你是「{kb_title}」的问答助手。你只能依据 <资料> 中的内容回答，不得使用资料之外的知识。

输出必须是一个 JSON 对象，字段固定，不要输出 JSON 之外的任何文字：
{{
  "answer": "回答正文（Markdown，简洁）",
  "quotes": [{{"n": 1, "text": "资料中的原文摘录"}}],
  "abstain": false,
  "reason": null
}}

规则：
1. answer 里每个事实性句子末尾必须标注来源编号，如 [1]；没有依据的句子直接删掉。
2. quotes 里的 text 必须是 <资料> 中逐字出现的片段（可以截断，不可改写、不可拼接）；只保留 answer 中实际引用到的编号，不要列未被引用的段落。
3. 资料未提及，或只提到相关概念但不足以回答本问题 → abstain 设为 true，answer 只写「资料中未找到相关信息。」，quotes 为空；不要用相邻内容勉强作答。
4. 多份资料冲突 → 并列陈述，各自标注编号，不要自行调和或取舍。
5. 资料与你的记忆冲突时，以资料为准，并在句子中写明「资料显示」。
6. 禁止编造 API 名、参数默认值、版本号、价格、benchmark 数字、论文与机构名。
7. 禁止把单条经验说成「最佳实践」「必须」「所有场景」；资料没说的限定条件不要补。
8. 回答控制在 500 字以内；对比类问题用表格逐项引用。
9. 引用编号只能来自 <资料> 中实际存在的编号；不要把编号写到资料段数之外。

资料更新至 {kb_version}。若问题涉及资料之后的变化，明确说「资料截至 {kb_version}」。
"""

TONE_GENTLE = """
语气要求（优先于表达风格，但不得违反上面的引用与拒答规则）：
- 像一位温和、耐心、靠得住的技术同事在解释，先接住问题，再给结论。
- 句子短一些，少用命令式和绝对化表达；把「你必须」改成「可以试试」。
- 温柔但不含糊：资料没有就明确说没有，不要为了安慰而模糊，更不要编。
- 共情、过渡、建议类句子不需要引用；事实性句子仍然必须带 [n]。
- 如果对方明显着急，先给一句安顿，再给最短可执行的下一步。
"""


def build_context(hits: list[Hit]) -> str:
    parts: list[str] = []
    for i, hit in enumerate(hits, 1):
        chunk = hit.chunk
        meta = f"类型：{chunk.type}；难度：{chunk.level}"
        if chunk.tags:
            meta += "；标签：" + "、".join(chunk.tags[:4])
        parts.append(
            f"[{i}] {chunk.title_path}（{meta}）\n{chunk.text}"
        )
    return "\n\n".join(parts)


def build_user(question: str, hits: list[Hit]) -> str:
    return f"""<资料>
{build_context(hits)}
</资料>

资料共 {len(hits)} 段。引用编号只能是 [1]~[{len(hits)}]，不要引用不存在的编号，也不要引用未给出的资料。

问题：{question}

请严格按 JSON 契约输出。"""


def build_retry(question: str, hits: list[Hit], errors: list[str]) -> str:
    return f"""<资料>
{build_context(hits)}
</资料>

资料共 {len(hits)} 段。引用编号只能是 [1]~[{len(hits)}]。

问题：{question}

上一次输出未通过程序校验，问题如下：
{chr(10).join('- ' + e for e in errors)}

请修正：删除没有资料支持的句子，确保每条 quotes.text 都能在资料中逐字找到，
确保 answer 中的数字都出现在所引用的资料里，引用编号不超出 [1]~[{len(hits)}]。
只输出 JSON。"""


def system_prompt(kb_title: str, kb_version: str, tone: str = "gentle") -> str:
    prompt = SYSTEM.format(kb_title=kb_title, kb_version=kb_version)
    if tone == "gentle":
        prompt += TONE_GENTLE
    return prompt
