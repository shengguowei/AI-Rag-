"""文本处理：分词、切分、表格/代码渲染、归一化。"""
from __future__ import annotations

import logging
import re
import unicodedata

import jieba

jieba.setLogLevel(logging.WARNING)

STOPWORDS = {
    "的", "了", "和", "是", "在", "有", "与", "及", "或", "对", "从", "把", "被",
    "这", "那", "一个", "一种", "什么", "怎么", "如何", "哪些", "为什么", "可以",
    "需要", "应该", "以及", "但是", "如果", "因为", "所以", "而且", "并且", "then",
    "the", "a", "an", "of", "to", "and", "or", "is", "are", "for", "in", "on",
}

_ASCII_WORD = re.compile(r"[a-zA-Z][a-zA-Z0-9_.\-+#]*")
_SENT_SPLIT = re.compile(r"(?<=[。！？!?；;\n])")
_MD_CHARS = re.compile(r"[*_`#>\[\]()]")


def normalize(text: str) -> str:
    """用于引用/数字比对的归一化：全半角、大小写、空白、Markdown 符号。"""
    text = unicodedata.normalize("NFKC", text or "")
    text = text.lower()
    text = _MD_CHARS.sub("", text)
    text = text.replace("|", " ")
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s*([，。；：、！？,.;:!?])\s*", r"\1", text)
    return text.strip()


def tokenize(text: str) -> list[str]:
    """中文检索分词：jieba 搜索模式 + 英文/数字词，过滤停用词与单字噪声。"""
    text = unicodedata.normalize("NFKC", text or "").lower()
    tokens: list[str] = []
    for word in jieba.lcut_for_search(text):
        word = word.strip()
        if not word or word in STOPWORDS:
            continue
        if _ASCII_WORD.fullmatch(word):
            tokens.append(word)
        elif re.search(r"[\u4e00-\u9fff]", word):
            if len(word) >= 2 or word.isdigit():
                tokens.append(word)
        elif word.isdigit():
            tokens.append(word)
    for word in _ASCII_WORD.findall(text):
        if word not in STOPWORDS:
            tokens.append(word)
    return tokens


def query_terms(question: str) -> list[str]:
    """给前端高亮用的词：去重、去掉过短与停用词。"""
    seen: list[str] = []
    for token in tokenize(question):
        if len(token) < 2 and not token.isdigit():
            continue
        if token not in seen:
            seen.append(token)
    return seen[:12]


def split_text(text: str, max_chars: int = 460, overlap: int = 60) -> list[str]:
    """按段落切分，超长段落再按句子/硬切；相邻块保留少量重叠。"""
    text = (text or "").strip()
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]

    paragraphs = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
    pieces: list[str] = []
    for para in paragraphs:
        if len(para) <= max_chars:
            pieces.append(para)
            continue
        sentences = [s for s in _SENT_SPLIT.split(para) if s]
        buf = ""
        for sent in sentences:
            if len(buf) + len(sent) <= max_chars:
                buf += sent
                continue
            if buf:
                pieces.append(buf.strip())
            while len(sent) > max_chars:
                pieces.append(sent[:max_chars])
                sent = sent[max_chars:]
            buf = sent
        if buf.strip():
            pieces.append(buf.strip())

    chunks: list[str] = []
    current = ""
    for piece in pieces:
        if not current:
            current = piece
        elif len(current) + 2 + len(piece) <= max_chars:
            current += "\n\n" + piece
        else:
            chunks.append(current)
            tail = current[-overlap:] if overlap and len(current) > overlap else ""
            if tail and len(tail) + 2 + len(piece) <= max_chars:
                current = (tail + "\n\n" + piece).strip()
            else:
                current = piece
    if current:
        chunks.append(current)
    return chunks


def render_table(head: list[str], rows: list[list[str]]) -> str:
    head = [str(h).replace("|", "\\|") for h in head]
    lines = ["| " + " | ".join(head) + " |",
             "| " + " | ".join(["---"] * len(head)) + " |"]
    for row in rows:
        cells = [str(c).replace("|", "\\|").replace("\n", " ") for c in row]
        if len(cells) < len(head):
            cells += [""] * (len(head) - len(cells))
        lines.append("| " + " | ".join(cells[: len(head)]) + " |")
    return "\n".join(lines)


def split_table(head: list[str], rows: list[list[str]], max_chars: int = 460) -> list[str]:
    """按行分组切表，每组重复表头，避免长表被 embedding 截断。"""
    if not rows:
        return [render_table(head, [])]
    groups: list[list[list[str]]] = []
    current: list[list[str]] = []
    size = len(render_table(head, []))
    for row in rows:
        row_len = sum(len(str(c)) for c in row) + 3 * len(head)
        if current and size + row_len > max_chars:
            groups.append(current)
            current = []
            size = len(render_table(head, []))
        current.append(row)
        size += row_len
    if current:
        groups.append(current)
    return [render_table(head, group) for group in groups]


def split_code(code: str, max_chars: int = 900) -> list[str]:
    code = (code or "").replace("\r\n", "\n").strip("\n")
    if not code:
        return []
    if len(code) <= max_chars:
        return [code]
    pieces: list[str] = []
    buf: list[str] = []
    size = 0
    for line in code.split("\n"):
        if buf and size + len(line) + 1 > max_chars:
            pieces.append("\n".join(buf))
            buf, size = [], 0
        buf.append(line)
        size += len(line) + 1
    if buf:
        pieces.append("\n".join(buf))
    return pieces


def truncate(text: str, limit: int = 240) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= limit else text[:limit].rstrip() + "……"


def short_title(path: str) -> str:
    """去掉 title_path 里重复的相邻层级（常见于 section == topic_title）。"""
    parts = [p.strip() for p in (path or "").split(" › ") if p.strip()]
    out: list[str] = []
    for part in parts:
        if not out or out[-1] != part:
            out.append(part)
    return " › ".join(out)


def plain(text: str, limit: int = 240) -> str:
    """把 Markdown/表格/代码块压成适合卡片摘要的纯文本。"""
    text = re.sub(r"```[a-zA-Z0-9+#-]*\n?", "", text or "").replace("```", "")
    lines: list[str] = []
    for line in text.split("\n"):
        line = line.strip()
        if not line or re.fullmatch(r"\|?[\s:|-]+\|?", line):
            continue
        line = line.replace("|", " ").lstrip("#").strip()
        if line:
            lines.append(line)
    return truncate(" ".join(lines), limit)


def text_for_speech(markdown: str, limit: int = 420) -> str:
    """把回答转成适合 TTS 朗读的纯文本：去代码/表格/引用编号/Markdown。"""
    text = markdown or ""
    text = re.sub(r"```.*?```", "（这里有一段代码，略过。）", text, flags=re.S)
    lines = []
    for line in text.split("\n"):
        line = line.strip()
        if not line or line.startswith("|") or re.fullmatch(r"[-*_]{3,}", line):
            continue
        lines.append(line)
    text = "\n".join(lines)
    text = re.sub(r"\[(\d{1,2})\]", "", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"^\s*[-+•]\s*", "", text, flags=re.M)
    text = re.sub(r"^\s*\d+[.、)]\s*", "", text, flags=re.M)
    text = re.sub(r"[*_`#>]", "", text)
    text = text.replace("›", "，").replace("—", "，")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([。！？，；：])", r"\1", text)
    text = text.replace("；", "。").replace("……", "。")
    if len(text) > limit:
        cut = text[:limit]
        stop = max(cut.rfind("。"), cut.rfind("！"), cut.rfind("？"))
        text = cut[: stop + 1] if stop > limit * 0.45 else cut.rstrip("，。 ") + "。"
    return text

