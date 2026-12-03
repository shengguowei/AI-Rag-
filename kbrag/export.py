"""把知识库源码导出为可检索的 chunks.jsonl。

设计原则（对应方案里的切分决策）：
- 一个「小节」= 一个块；只有超过 700 字才二次切分。
- 表格整块保留并重复表头；代码单独成块；术语一条一块。
- 每块带分类/分组/难度/标签/锚点，供过滤与引用回链。
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import Config
from .schema import Chunk
from .text import normalize, render_table, split_code, split_table, split_text

LABELS = {"warn": "注意", "tip": "提示", "info": "说明", "danger": "警告"}


def _load_categories(source_build: Path) -> list[dict[str, Any]]:
    if not source_build.exists():
        raise FileNotFoundError(
            f"找不到知识库源码：{source_build}\n"
            "仓库使用者无需 export，直接使用已提交的 data/chunks.jsonl；"
            "开发者请在 config.yaml 里把 data.source_build 指到 _build/build.py。"
        )
    spec = importlib.util.spec_from_file_location("kb_build", source_build)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载 {source_build}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["kb_build"] = mod
    spec.loader.exec_module(mod)
    return mod.load_categories()


def _join(value: Any) -> str:
    if not value:
        return ""
    if isinstance(value, list):
        return "\n".join(str(v) for v in value)
    return str(value)


def _body(sec: dict[str, Any]) -> tuple[str, str]:
    """返回 (类型, 正文)；正文不带标题。"""
    typ = sec.get("type") or "text"
    if typ == "text":
        return typ, "\n\n".join(str(p) for p in sec.get("p", []))
    if typ == "list":
        items = [str(i) for i in sec.get("items", [])]
        return typ, "\n".join(f"- {i}" for i in items)
    if typ == "steps":
        lines = []
        for idx, item in enumerate(sec.get("items", []), 1):
            if isinstance(item, dict):
                head = str(item.get("t", "")).strip()
                desc = str(item.get("d", "")).strip()
                lines.append(f"{idx}. {head}：{desc}" if head else f"{idx}. {desc}")
            else:
                lines.append(f"{idx}. {item}")
        return typ, "\n".join(lines)
    if typ == "callout":
        label = LABELS.get(str(sec.get("kind", "")), "补充")
        title = str(sec.get("t", "")).strip()
        body = _join(sec.get("p"))
        head = f"{label}：{title}" if title else label
        return typ, (head + "\n" + body).strip()
    if typ == "quote":
        return typ, "\n".join(str(p) for p in sec.get("p", []))
    return typ, ""


def build_chunks(cfg: Config) -> list[Chunk]:
    cats = _load_categories(cfg.source_build)  # type: ignore[arg-type]
    chunks: list[Chunk] = []
    ids: set[str] = set()

    def add(chunk: Chunk) -> None:
        if chunk.id in ids:
            raise ValueError(f"chunk id 重复：{chunk.id}")
        ids.add(chunk.id)
        chunks.append(chunk)

    for cat in cats:
        cat_id = cat["id"]
        cat_name = cat["name"]
        for topic in cat["topics"]:
            topic_id = topic["id"]
            title = topic["title"]
            level = topic.get("level", "进阶")
            tags = list(topic.get("tags", []))
            group = topic.get("group", "")
            section_no = 0
            no_head = 0

            for sec in topic.get("sections", []):
                if sec.get("h"):
                    section_no += 1
                    sid = f"s{section_no}"
                else:
                    no_head += 1
                    sid = f"s0x{no_head}"
                heading = str(sec.get("h") or title).strip()
                anchor = f"{cat_id}-{topic_id}-{section_no}" if section_no else ""
                url = f"#/topic/{cat_id}/{topic_id}"
                typ = sec.get("type") or "text"

                if typ == "terms":
                    for i, item in enumerate(sec.get("items", [])):
                        if not isinstance(item, dict):
                            continue
                        name = str(item.get("t", "")).strip()
                        en = str(item.get("en", "")).strip()
                        parts = [f"术语：{name}"]
                        if en and en != name:
                            parts.append(f"英文：{en}")
                        if item.get("short"):
                            parts.append(f"一句话：{item['short']}")
                        if item.get("detail"):
                            parts.append(f"详细解释：{_join(item['detail'])}")
                        if item.get("scene"):
                            parts.append(f"应用场景：{_join(item['scene'])}")
                        if item.get("warn"):
                            parts.append(f"常见误用：{_join(item['warn'])}")
                        text = "\n".join(parts).strip()
                        if not text:
                            continue
                        add(Chunk(
                            id=f"{cat_id}/{topic_id}/{sid}/t{i}",
                            cat=cat_id, cat_name=cat_name, group=group,
                            topic=topic_id, topic_title=title,
                            section=heading, section_no=section_no, anchor=anchor,
                            type="term", level=level, tags=tags, text=text,
                            part=i,
                            title_path=f"{cat_name} › {title} › {name}",
                        ))
                    continue

                if typ == "table":
                    head = [str(h) for h in sec.get("head", [])]
                    rows = sec.get("rows", [])
                    parts = split_table(head, rows)
                    for i, table_md in enumerate(parts):
                        text = f"表：{heading}\n{table_md}".strip()
                        add(Chunk(
                            id=f"{cat_id}/{topic_id}/{sid}" + (f"/p{i}" if len(parts) > 1 else ""),
                            cat=cat_id, cat_name=cat_name, group=group,
                            topic=topic_id, topic_title=title,
                            section=heading, section_no=section_no, anchor=anchor,
                            type="table", level=level, tags=tags, text=text,
                            part=i,
                            title_path=f"{cat_name} › {title} › {heading}",
                        ))
                    continue

                if typ == "code":
                    code = str(sec.get("code", ""))
                    lang = str(sec.get("lang", "")).strip()
                    pieces = split_code(code)
                    for i, piece in enumerate(pieces):
                        fence = f"```{lang}" if lang else "```"
                        text = f"代码：{heading}\n{fence}\n{piece}\n```"
                        add(Chunk(
                            id=f"{cat_id}/{topic_id}/{sid}" + (f"/p{i}" if len(pieces) > 1 else ""),
                            cat=cat_id, cat_name=cat_name, group=group,
                            topic=topic_id, topic_title=title,
                            section=heading, section_no=section_no, anchor=anchor,
                            type="code", level=level, tags=tags, text=text,
                            part=i,
                            title_path=f"{cat_name} › {title} › {heading}",
                        ))
                    continue

                _, body = _body(sec)
                if not body.strip():
                    continue
                prefix = ""
                if typ == "table":
                    prefix = f"表：{heading}\n"
                elif typ == "list":
                    prefix = f"要点：{heading}\n"
                elif typ == "steps":
                    prefix = f"步骤：{heading}\n"
                for i, piece in enumerate(split_text(body)):
                    text = f"{prefix}{piece}".strip()
                    add(Chunk(
                        id=f"{cat_id}/{topic_id}/{sid}" + (f"/p{i}" if i else ""),
                        cat=cat_id, cat_name=cat_name, group=group,
                        topic=topic_id, topic_title=title,
                        section=heading, section_no=section_no, anchor=anchor,
                        type=typ, level=level, tags=tags, text=text,
                        part=i,
                        title_path=f"{cat_name} › {title} › {heading}",
                    ))
    return chunks


def export(cfg: Config) -> dict[str, Any]:
    chunks = build_chunks(cfg)
    cfg.chunks_path.parent.mkdir(parents=True, exist_ok=True)
    with cfg.chunks_path.open("w", encoding="utf-8") as fh:
        for chunk in chunks:
            fh.write(json.dumps(chunk.to_dict(), ensure_ascii=False) + "\n")

    chars = [len(c.text) for c in chunks]
    by_type = Counter(c.type for c in chunks)
    by_cat = Counter(c.cat for c in chunks)
    dupes = Counter(normalize(c.text) for c in chunks)
    duplicate_groups = sum(1 for n, v in dupes.items() if v > 1 and n)

    stats = {
        "built_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "kb_version": cfg.kb.version,
        "chunks": len(chunks),
        "topics": len({c.topic for c in chunks}),
        "categories": len({c.cat for c in chunks}),
        "chars": sum(chars),
        "avg_chars": round(sum(chars) / max(len(chars), 1), 1),
        "max_chars": max(chars) if chars else 0,
        "by_type": dict(by_type),
        "by_category": dict(by_cat),
        "duplicate_text_groups": duplicate_groups,
    }
    (cfg.chunks_path.parent / "chunks.stats.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return stats


def main(cfg: Config | None = None) -> None:
    from .config import load_config

    cfg = cfg or load_config()
    stats = export(cfg)
    print(f"已导出 {stats['chunks']} 个 chunk → {cfg.chunks_path}")
    print(f"  分类 {stats['categories']} · 条目 {stats['topics']} · 总字数 {stats['chars']:,}")
    print(f"  平均 {stats['avg_chars']} 字 · 最长 {stats['max_chars']} 字")
    print(f"  类型分布：{stats['by_type']}")
    if stats["duplicate_text_groups"]:
        print(f"  注意：{stats['duplicate_text_groups']} 组重复文本")


if __name__ == "__main__":
    main()
