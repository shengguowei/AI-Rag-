"""数据模型。"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Chunk:
    id: str
    cat: str
    cat_name: str
    group: str
    topic: str
    topic_title: str
    section: str
    section_no: int
    anchor: str
    type: str
    level: str
    tags: list[str] = field(default_factory=list)
    text: str = ""
    part: int = 0
    title_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Chunk":
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class Hit:
    chunk: Chunk
    score: float = 0.0
    dense_score: float = 0.0
    bm25_score: float = 0.0
    rrf_score: float = 0.0
    rank: int = 0
    matched: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.chunk.id,
            "score": round(self.score, 4),
            "dense": round(self.dense_score, 4),
            "bm25": round(self.bm25_score, 4),
            "rrf": round(self.rrf_score, 4),
            "rank": self.rank,
            "cat": self.chunk.cat,
            "cat_name": self.chunk.cat_name,
            "group": self.chunk.group,
            "topic": self.chunk.topic,
            "topic_title": self.chunk.topic_title,
            "section": self.chunk.section,
            "section_no": self.chunk.section_no,
            "anchor": self.chunk.anchor,
            "type": self.chunk.type,
            "level": self.chunk.level,
            "tags": self.chunk.tags,
            "title_path": self.chunk.title_path,
            "text": self.chunk.text,
        }
