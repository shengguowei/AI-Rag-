"""索引：向量 + BM25 + 元数据，全部落在本地 data/index/。"""
from __future__ import annotations

import hashlib
import json
import os
import pickle
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Iterable

import numpy as np

from .config import Config
from .schema import Chunk, Hit
from .text import tokenize


def sha256_file(path: Path) -> str:
    """按规范化换行后的内容做哈希：Windows/Linux 检出不应导致索引失效。"""
    data = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def load_chunks(path: Path) -> list[Chunk]:
    if not path.exists():
        raise FileNotFoundError(
            f"找不到 {path}。仓库里应已提交 data/chunks.jsonl；"
            "开发者请先运行 `python -m kbrag export`。"
        )
    chunks: list[Chunk] = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                chunks.append(Chunk.from_dict(json.loads(line)))
    return chunks


def bm25_document(chunk: Chunk) -> str:
    """BM25 用文本：标题路径重复两次，保证「专名命中标题」的块排得更靠前。"""
    return (chunk.title_path + " ") * 2 + chunk.text


def build_bm25(chunks: list[Chunk]):
    from rank_bm25 import BM25Okapi

    tokenized = [tokenize(bm25_document(c)) for c in chunks]
    return BM25Okapi(tokenized), tokenized


class Index:
    def __init__(self, cfg: Config, chunks: list[Chunk], vectors: np.ndarray,
                 bm25, manifest: dict):
        self.cfg = cfg
        self.chunks = chunks
        self.vectors = vectors
        self.bm25 = bm25
        self.manifest = manifest
        self._model = None
        self._titles: list[set[str]] | None = None

    def _title_sets(self) -> list[set[str]]:
        if self._titles is None:
            self._titles = [set(tokenize(c.title_path)) for c in self.chunks]
        return self._titles

    # ------------------------------------------------------------------
    # 构建 / 加载
    # ------------------------------------------------------------------
    @classmethod
    def build(cls, cfg: Config, *, quiet: bool = False) -> "Index":
        chunks = load_chunks(cfg.chunks_path)
        if not chunks:
            raise ValueError("chunks 为空，无法建索引")

        cache_dir = cfg.resolve(cfg.embedding.cache_dir)
        cache_dir.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("HF_ENDPOINT", cfg.embedding.hf_endpoint)
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

        from fastembed import TextEmbedding

        started = time.time()
        if not quiet:
            print(f"[index] 加载嵌入模型 {cfg.embedding.model} …")
        model = TextEmbedding(model_name=cfg.embedding.model, cache_dir=str(cache_dir))

        docs = [f"{c.title_path}\n{c.text}" for c in chunks]
        if not quiet:
            print(f"[index] 编码 {len(docs)} 个 chunk（CPU 约 10 个/秒）…")
        vectors = np.zeros((len(docs), 0), dtype=np.float32)
        batch = max(8, cfg.embedding.batch_size)
        done = 0
        for start in range(0, len(docs), batch):
            part = docs[start:start + batch]
            encoded = np.asarray(list(model.embed(part, batch_size=batch)), dtype=np.float32)
            if vectors.shape[1] == 0:
                vectors = np.zeros((len(docs), encoded.shape[1]), dtype=np.float32)
            vectors[start:start + len(encoded)] = encoded
            done += len(encoded)
            if not quiet and (done % 512 == 0 or done == len(docs)):
                elapsed = time.time() - started
                rate = done / max(elapsed, 1e-6)
                eta = (len(docs) - done) / max(rate, 1e-6)
                print(f"[index] {done}/{len(docs)}  {rate:.1f}/s  ETA {eta/60:.1f} min")

        # L2 归一化后，余弦相似度 = 内积
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        vectors = vectors / np.clip(norms, 1e-8, None)

        if not quiet:
            print("[index] 构建 BM25 …")
        bm25, tokenized = build_bm25(chunks)

        cfg.index_dir.mkdir(parents=True, exist_ok=True)
        np.save(cfg.index_dir / "vectors.npy", vectors.astype(np.float32))
        with (cfg.index_dir / "bm25.pkl").open("wb") as fh:
            pickle.dump({"tokenized": tokenized, "bm25": bm25}, fh, protocol=4)

        by_type = Counter(c.type for c in chunks)
        by_cat = Counter(c.cat for c in chunks)
        manifest = {
            "built_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "model": cfg.embedding.model,
            "dim": int(vectors.shape[1]),
            "count": len(chunks),
            "chunks_sha256": sha256_file(cfg.chunks_path),
            "kb_version": cfg.kb.version,
            "build_seconds": round(time.time() - started, 1),
            "by_type": dict(by_type),
            "by_category": dict(by_cat),
        }
        (cfg.index_dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if not quiet:
            print(f"[index] 完成，用时 {manifest['build_seconds']}s → {cfg.index_dir}")
        return cls(cfg, chunks, vectors, bm25, manifest)

    @classmethod
    def load(cls, cfg: Config, *, build_if_missing: bool = True, quiet: bool = False) -> "Index":
        manifest_path = cfg.index_dir / "manifest.json"
        if not manifest_path.exists():
            if build_if_missing:
                return cls.build(cfg, quiet=quiet)
            raise FileNotFoundError(
                f"索引不存在：{cfg.index_dir}。先运行 `python -m kbrag build`。"
            )
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        current = sha256_file(cfg.chunks_path)
        if current != manifest.get("chunks_sha256"):
            raise RuntimeError(
                "chunks.jsonl 已变化，索引过期。请运行 `python -m kbrag build --force` 重建。"
            )
        chunks = load_chunks(cfg.chunks_path)
        vectors = np.load(cfg.index_dir / "vectors.npy").astype(np.float32)
        if vectors.shape[0] != len(chunks):
            raise RuntimeError("索引与 chunks 数量不一致，请重建索引。")
        with (cfg.index_dir / "bm25.pkl").open("rb") as fh:
            payload = pickle.load(fh)
        return cls(cfg, chunks, vectors, payload["bm25"], manifest)

    # ------------------------------------------------------------------
    # 检索
    # ------------------------------------------------------------------
    def _ensure_model(self):
        if self._model is None:
            os.environ.setdefault("HF_ENDPOINT", self.cfg.embedding.hf_endpoint)
            from fastembed import TextEmbedding

            self._model = TextEmbedding(
                model_name=self.cfg.embedding.model,
                cache_dir=str(self.cfg.resolve(self.cfg.embedding.cache_dir)),
            )
        return self._model

    def warmup(self) -> None:
        # 构造 TextEmbedding 只是加载配置，ONNX session 在第一次 embed 时才建；
        # jieba 词典同样是懒加载。这里各跑一次，避免第一条问题承担初始化时间。
        from .text import tokenize

        tokenize("预热 检索 向量")
        self._title_sets()
        self.embed_query("预热")

    def embed_query(self, query: str) -> np.ndarray:
        model = self._ensure_model()
        vector = np.asarray(list(model.query_embed([query])), dtype=np.float32)[0]
        norm = np.linalg.norm(vector)
        return vector / (norm if norm else 1.0)

    def _allowed(self, category: str | None, level: str | None) -> np.ndarray | None:
        if not category and not level:
            return None
        mask = np.ones(len(self.chunks), dtype=bool)
        for i, chunk in enumerate(self.chunks):
            if category and chunk.cat != category:
                mask[i] = False
            if level and chunk.level != level:
                mask[i] = False
        return mask

    def search(self, query: str, *, category: str | None = None, level: str | None = None,
               mode: str = "hybrid", k: int | None = None) -> list[Hit]:
        ret = self.cfg.retrieval
        k = k or ret.final_k
        allowed = self._allowed(category, level)
        q_tokens = tokenize(query)

        bm25_scores = np.zeros(len(self.chunks), dtype=np.float32)
        if q_tokens:
            bm25_scores = np.asarray(self.bm25.get_scores(q_tokens), dtype=np.float32)
            bm25_scores = np.maximum(bm25_scores, 0)
        if allowed is not None:
            bm25_scores = np.where(allowed, bm25_scores, -1.0)

        dense_scores = np.zeros(len(self.chunks), dtype=np.float32)
        if mode in ("hybrid", "dense"):
            dense_scores = self.vectors @ self.embed_query(query)
            if allowed is not None:
                dense_scores = np.where(allowed, dense_scores, -1.0)

        bm25_top: list[int] = []
        if mode in ("hybrid", "bm25"):
            bm25_top = [int(i) for i in np.argsort(-bm25_scores)[: ret.bm25_top_k]
                        if bm25_scores[i] > 0]
        dense_top: list[int] = []
        if mode in ("hybrid", "dense"):
            dense_top = [int(i) for i in np.argsort(-dense_scores)[: ret.dense_top_k]]

        rrf: dict[int, float] = defaultdict(float)
        for rank, idx in enumerate(bm25_top):
            rrf[idx] += 1.0 / (ret.rrf_k + rank + 1)
        for rank, idx in enumerate(dense_top):
            rrf[idx] += 1.0 / (ret.rrf_k + rank + 1)

        if not rrf:
            return []

        # 标题命中加成：专名/型号/主题词出现在 title_path 里，是比正文更强的信号
        qset = set(q_tokens)
        titles = self._title_sets()
        for idx in list(rrf):
            hits = len(qset & titles[idx])
            if hits:
                rrf[idx] += min(0.005, 0.0018 * hits)

        order = sorted(rrf, key=lambda i: (rrf[i], dense_scores[i]), reverse=True)
        # 同一个条目最多保留 max_per_topic 块，避免上下文被同一主题占满
        per_topic: Counter[str] = Counter()
        candidates: list[int] = []
        for idx in order:
            topic = self.chunks[idx].topic
            if per_topic[topic] >= ret.max_per_topic:
                continue
            per_topic[topic] += 1
            candidates.append(idx)
            if len(candidates) >= max(30, k * 6):
                break

        # MMR：在相关性与多样性之间取平衡
        rmin = min(rrf[i] for i in candidates)
        rmax = max(rrf[i] for i in candidates)
        span = max(rmax - rmin, 1e-9)
        selected: list[int] = []
        pool = list(candidates)
        while pool and len(selected) < k:
            best_idx, best_val = -1, -1e9
            for idx in pool:
                rel = (rrf[idx] - rmin) / span
                sim = 0.0
                if selected:
                    sim = float(np.max(self.vectors[selected] @ self.vectors[idx]))
                val = ret.mmr_lambda * rel - (1 - ret.mmr_lambda) * sim
                if val > best_val:
                    best_idx, best_val = idx, val
            selected.append(best_idx)
            pool.remove(best_idx)

        hits: list[Hit] = []
        for rank, idx in enumerate(selected, 1):
            chunk = self.chunks[idx]
            matched = [t for t in set(q_tokens) if t in chunk.text.lower()][:6]
            hits.append(Hit(
                chunk=chunk,
                score=float(rrf[idx]),
                dense_score=float(dense_scores[idx]),
                bm25_score=float(bm25_scores[idx]),
                rrf_score=float(rrf[idx]),
                rank=rank,
                matched=matched,
            ))
        return hits

    def stats(self) -> dict:
        return {
            "chunks": len(self.chunks),
            "topics": len({c.topic for c in self.chunks}),
            "categories": len({c.cat for c in self.chunks}),
            "by_type": Counter(c.type for c in self.chunks).most_common(),
            "manifest": self.manifest,
        }

    def categories(self) -> list[dict]:
        counts = Counter(c.cat for c in self.chunks)
        names: dict[str, str] = {}
        for chunk in self.chunks:
            names.setdefault(chunk.cat, chunk.cat_name)
        return [
            {"id": cat, "name": names[cat], "count": counts[cat]}
            for cat in sorted(counts, key=lambda x: -counts[x])
        ]


def rebuild_bm25(cfg: Config) -> dict:
    """只重建 BM25（不改向量），用于调整标题权重等低成本实验。"""
    chunks = load_chunks(cfg.chunks_path)
    bm25, tokenized = build_bm25(chunks)
    with (cfg.index_dir / "bm25.pkl").open("wb") as fh:
        pickle.dump({"tokenized": tokenized, "bm25": bm25}, fh, protocol=4)
    return {"chunks": len(chunks), "avg_tokens": round(sum(len(t) for t in tokenized) / max(len(tokenized), 1), 1)}
