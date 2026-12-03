"""输出校验：引用回链、数字一致、专名核验、拒答一致性。

原则：只做程序能证明的事；证明不了的进 warnings，不轻易阻断。
"""
from __future__ import annotations

import re

from .schema import Hit
from .text import normalize, tokenize

CITE_RE = re.compile(r"\[(\d{1,2})\]")
NUM_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:%|％)?")
LIST_PREFIX_RE = re.compile(r"(?m)^\s*(?:\d+[.、)]|[-*+])\s+")
CODE_RE = re.compile(r"`([^`]{1,60})`")
SENT_SPLIT = re.compile(r"(?<=[。！？!?])|\n+")

REFUSAL_HINT = "资料中未找到"
SMALL_INT_LIMIT = 10
CLAIM_MIN_OVERLAP = 0.18


def _numbers(text: str) -> set[str]:
    text = CITE_RE.sub(" ", text or "")
    text = LIST_PREFIX_RE.sub("", text)
    text = text.replace("％", "%")
    found: set[str] = set()
    for raw in NUM_RE.findall(text):
        raw = raw.replace(" ", "")
        if raw.endswith("%"):
            found.add(raw)
            continue
        try:
            value = float(raw)
        except ValueError:
            continue
        if value.is_integer():
            found.add(str(int(value)))
        else:
            found.add(str(value))
    return found


def _is_small_int(value: str) -> bool:
    if value.endswith("%"):
        return False
    try:
        number = float(value)
    except ValueError:
        return False
    return number.is_integer() and 0 <= number <= SMALL_INT_LIMIT


def _is_year(value: str) -> bool:
    if value.endswith("%"):
        return False
    try:
        number = int(float(value))
    except ValueError:
        return False
    return 1900 <= number <= 2099 and str(number) == value


def _claim_support(answer: str, hits: list[Hit], stats: dict, warnings: list[str]) -> None:
    """逐句检查带 [n] 的断言是否与所引片段有足够词面重合。

    这是一个低成本代理指标，不是 NLI；阈值故意偏松，只把明显「引错段」的句子标出来。
    """
    claims = 0
    supported = 0
    for sentence in SENT_SPLIT.split(answer or ""):
        sentence = sentence.strip()
        if len(sentence) < 8:
            continue
        numbers = [int(n) for n in CITE_RE.findall(sentence)]
        if not numbers:
            continue
        text = CITE_RE.sub("", sentence).strip()
        tokens = {t for t in tokenize(text) if not t.isdigit()}
        if len(tokens) < 3:
            continue
        context = "\n".join(
            hits[n - 1].chunk.text for n in numbers if 1 <= n <= len(hits)
        )
        context_tokens = set(tokenize(context))
        overlap = len(tokens & context_tokens) / max(len(tokens), 1)
        claims += 1
        if overlap >= CLAIM_MIN_OVERLAP:
            supported += 1
        elif overlap < 0.1 and len(warnings) < 6:
            warnings.append(f"句子与所引 {numbers} 的词面重合仅 {overlap:.2f}，可能引错段落")
    stats["claims"] = claims
    stats["supported_claims"] = supported
    stats["claim_support_rate"] = round(supported / claims, 3) if claims else None


def sanitize_payload(payload: dict, hits: list[Hit]) -> tuple[dict, bool]:
    """确定性修复：丢掉不匹配的摘录、删掉含无出处数字的句子。

    只用于校验失败后的兜底，不改变「事实必须有出处」的规则。
    """
    if not isinstance(payload, dict) or payload.get("abstain"):
        return payload, False
    data = dict(payload)
    changed = False

    quotes = payload.get("quotes") or []
    kept_quotes = []
    for quote in quotes:
        try:
            n = int(quote.get("n"))
            text = str(quote.get("text") or "")
        except (TypeError, ValueError, AttributeError):
            changed = True
            continue
        if 1 <= n <= len(hits) and normalize(text) in normalize(hits[n - 1].chunk.text):
            kept_quotes.append(quote)
        else:
            changed = True
    if changed:
        data["quotes"] = kept_quotes

    answer = str(data.get("answer") or "")
    kept = []
    for sentence in re.split(r"(?<=[。！？!?])", answer):
        if not sentence.strip():
            continue
        numbers = [int(n) for n in CITE_RE.findall(sentence)]
        if numbers:
            context = "\n".join(hits[n - 1].chunk.text for n in numbers if 1 <= n <= len(hits))
            answer_nums = _numbers(sentence)
            context_nums = _numbers(context)
            bad = {value for value in answer_nums - context_nums if not _is_small_int(value)}
            if bad:
                changed = True
                continue
        kept.append(sentence)
    if kept:
        data["answer"] = "".join(kept)
    return data, changed


def verify(payload: dict, hits: list[Hit]) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    stats = {"citations": 0, "quotes": 0, "numbers": 0, "matched_numbers": 0}

    if not isinstance(payload, dict):
        return {"passed": False, "errors": ["输出不是 JSON 对象"], "warnings": [], "stats": stats}

    answer = str(payload.get("answer") or "").strip()
    abstain = bool(payload.get("abstain"))
    quotes = payload.get("quotes") or []
    if not isinstance(quotes, list):
        quotes = []
        warnings.append("quotes 不是数组，已忽略")

    if abstain:
        if CITE_RE.search(answer):
            errors.append("拒答答案里不应出现引用编号")
        if quotes:
            warnings.append("拒答时仍给出了摘录")
        if REFUSAL_HINT not in answer and "未找到" not in answer:
            warnings.append("abstain=true 但答案不是标准拒答话术")
        return {
            "passed": not errors,
            "errors": errors,
            "warnings": warnings,
            "stats": stats,
        }

    if not answer:
        errors.append("answer 为空")
        return {"passed": False, "errors": errors, "warnings": warnings, "stats": stats}

    cited = [int(n) for n in CITE_RE.findall(answer)]
    cited = list(dict.fromkeys(cited))
    stats["citations"] = len(cited)
    if not cited:
        errors.append("答案没有任何 [n] 引用")
    for n in cited:
        if not 1 <= n <= len(hits):
            errors.append(f"引用编号 [{n}] 越界（资料只有 {len(hits)} 段）")

    cited_hits = [hits[n - 1] for n in cited if 1 <= n <= len(hits)]
    cited_text = "\n".join(h.chunk.text for h in cited_hits)
    cited_norm = normalize(cited_text)

    # ---- 引用摘录：必须逐字出现在对应资料里 ----
    for quote in quotes:
        if not isinstance(quote, dict):
            warnings.append("quotes 里有一项不是对象")
            continue
        try:
            n = int(quote.get("n"))
        except (TypeError, ValueError):
            warnings.append("摘录缺少合法编号")
            continue
        text = str(quote.get("text") or "").strip()
        stats["quotes"] += 1
        if not 1 <= n <= len(hits):
            errors.append(f"摘录编号 [{n}] 越界")
            continue
        if n not in cited:
            # 未被正文引用的摘录不参与「是否支持答案」的判定，避免噪声摘录误杀
            warnings.append(f"摘录 [{n}] 未被正文引用，已忽略")
            continue
        if len(text) < 6:
            warnings.append(f"摘录 [{n}] 过短，无法核验")
        if normalize(text) not in normalize(hits[n - 1].chunk.text):
            errors.append(f"摘录 [{n}] 与原文不匹配（疑似改写）")

    # ---- 数字：答案中的数字必须在被引用的资料里出现 ----
    if not stats["quotes"]:
        warnings.append("没有提供 quotes，摘录无法核验")
    answer_nums = _numbers(answer)
    context_nums = _numbers(cited_text)
    stats["numbers"] = len(answer_nums)
    stats["matched_numbers"] = len(answer_nums & context_nums)
    for value in sorted(answer_nums - context_nums):
        if _is_year(value):
            errors.append(f"年份 {value} 没有出处")
        elif _is_small_int(value):
            warnings.append(f"小整数 {value} 未在资料中出现（可能是序号）")
        else:
            errors.append(f"数字 {value} 没有出处")

    # ---- 专名：反引号里的 API / 参数名要在资料中出现 ----
    for token in CODE_RE.findall(answer):
        token = token.strip()
        if len(token) < 3:
            continue
        if normalize(token) not in cited_norm:
            warnings.append(f"专名 `{token}` 未在所引资料中出现")

    if REFUSAL_HINT in answer:
        warnings.append("回答里出现拒答话术，但 abstain=false")

    _claim_support(answer, hits, stats, warnings)

    return {
        "passed": not errors,
        "errors": errors,
        "warnings": warnings,
        "stats": stats,
    }
