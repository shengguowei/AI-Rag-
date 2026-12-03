"""配置加载：YAML + .env + 环境变量覆盖。"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent


def default_env_file() -> Path:
    """开发时用仓库根 .env；打包后写到用户目录，避免安装目录只读。"""
    override = os.getenv("AI_KB_ENV_FILE")
    if override:
        return Path(override)
    if getattr(sys, "frozen", False):
        # one-folder 安装包：程序目录本身可写（安装器按当前用户安装）
        return Path(sys.executable).resolve().parent / ".env"
    return ROOT / ".env"


def _env(*names: str) -> str | None:
    for name in names:
        value = os.getenv(name)
        if value:
            return value
    return None


@dataclass
class RetrievalConfig:
    bm25_top_k: int = 50
    dense_top_k: int = 50
    final_k: int = 6
    rrf_k: int = 60
    max_per_topic: int = 2
    mmr_lambda: float = 0.82
    abstain_dense: float = 0.58
    abstain_bm25: float = 20.0
    abstain_rrf: float = 0.033


@dataclass
class LLMConfig:
    enabled: bool = True
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-chat"
    api_key_env: str = "DEEPSEEK_API_KEY"
    temperature: float = 0.1
    max_tokens: int = 1200
    timeout: int = 60
    api_key: str = ""

    @property
    def ready(self) -> bool:
        return bool(self.enabled and self.api_key)


@dataclass
class EmbeddingConfig:
    model: str = "BAAI/bge-small-zh-v1.5"
    cache_dir: str = ".cache/fastembed"
    batch_size: int = 32
    hf_endpoint: str = "https://hf-mirror.com"


@dataclass
class ServerConfig:
    host: str = "127.0.0.1"
    port: int = 8000


@dataclass
class SecurityConfig:
    demo_token_env: str = "DEMO_TOKEN"
    per_ip_per_minute: int = 20
    daily_requests: int = 300
    trust_proxy: bool = False
    disable_docs: bool = False
    demo_token: str = ""


@dataclass
class KBConfig:
    title: str = "AI 全栈知识库"
    version: str = "2026-11"
    public_url: str = ""


@dataclass
class Config:
    root: Path
    chunks_path: Path
    index_dir: Path
    source_build: Path | None
    env_file: Path
    embedding: EmbeddingConfig
    retrieval: RetrievalConfig
    llm: LLMConfig
    server: ServerConfig
    security: SecurityConfig
    kb: KBConfig
    raw: dict[str, Any] = field(default_factory=dict)

    def resolve(self, value: str) -> Path:
        path = Path(value)
        return path if path.is_absolute() else (self.root / path)


def load_config(path: str | Path | None = None, *, load_dotenv_file: bool = True) -> Config:
    env_file = default_env_file()
    if load_dotenv_file:
        try:
            from dotenv import load_dotenv

            load_dotenv(env_file, override=False)
        except Exception:  # pragma: no cover - dotenv is optional at runtime
            pass

    cfg_path = Path(path) if path else ROOT / "config.yaml"
    raw: dict[str, Any] = {}
    if cfg_path.exists():
        raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}

    data = raw.get("data", {}) or {}
    emb = raw.get("embedding", {}) or {}
    ret = raw.get("retrieval", {}) or {}
    llm = raw.get("llm", {}) or {}
    srv = raw.get("server", {}) or {}
    sec = raw.get("security", {}) or {}
    kb = raw.get("kb", {}) or {}

    root = ROOT
    chunks_path = Path(data.get("chunks", "data/chunks.jsonl"))
    index_dir = Path(data.get("index_dir", "data/index"))
    source = data.get("source_build")
    source_build = Path(source) if source else None
    if source_build and not source_build.is_absolute():
        source_build = root / source_build

    env_base = _env("LLM_BASE_URL")
    env_model = _env("LLM_MODEL")
    env_key = _env("LLM_API_KEY") or os.getenv(llm.get("api_key_env", "DEEPSEEK_API_KEY"), "")

    return Config(
        root=root,
        chunks_path=chunks_path if chunks_path.is_absolute() else root / chunks_path,
        index_dir=index_dir if index_dir.is_absolute() else root / index_dir,
        source_build=source_build,
        env_file=env_file,
        embedding=EmbeddingConfig(
            model=emb.get("model", EmbeddingConfig.model),
            cache_dir=emb.get("cache_dir", EmbeddingConfig.cache_dir),
            batch_size=int(emb.get("batch_size", EmbeddingConfig.batch_size)),
            hf_endpoint=emb.get("hf_endpoint", EmbeddingConfig.hf_endpoint),
        ),
        retrieval=RetrievalConfig(
            bm25_top_k=int(ret.get("bm25_top_k", 50)),
            dense_top_k=int(ret.get("dense_top_k", 50)),
            final_k=int(ret.get("final_k", 6)),
            rrf_k=int(ret.get("rrf_k", 60)),
            max_per_topic=int(ret.get("max_per_topic", 2)),
            mmr_lambda=float(ret.get("mmr_lambda", 0.82)),
            abstain_dense=float(ret.get("abstain_dense", 0.58)),
            abstain_bm25=float(ret.get("abstain_bm25", 20.0)),
            abstain_rrf=float(ret.get("abstain_rrf", 0.033)),
        ),
        llm=LLMConfig(
            enabled=bool(llm.get("enabled", True)),
            base_url=env_base or llm.get("base_url", LLMConfig.base_url),
            model=env_model or llm.get("model", LLMConfig.model),
            api_key_env=llm.get("api_key_env", "DEEPSEEK_API_KEY"),
            temperature=float(llm.get("temperature", 0.1)),
            max_tokens=int(llm.get("max_tokens", 1200)),
            timeout=int(llm.get("timeout", 60)),
            api_key=env_key or "",
        ),
        server=ServerConfig(
            host=srv.get("host", "127.0.0.1"),
            port=int(srv.get("port", 8000)),
        ),
        security=SecurityConfig(
            demo_token_env=sec.get("demo_token_env", "DEMO_TOKEN"),
            per_ip_per_minute=int(sec.get("per_ip_per_minute", 20)),
            daily_requests=int(sec.get("daily_requests", 300)),
            trust_proxy=(
                os.getenv("TRUST_PROXY", "").lower() in ("1", "true", "yes")
                or bool(sec.get("trust_proxy", False))
            ),
            disable_docs=bool(sec.get("disable_docs", False)),
            demo_token=os.getenv(sec.get("demo_token_env", "DEMO_TOKEN"), ""),
        ),
        kb=KBConfig(
            title=kb.get("title", KBConfig.title),
            version=str(kb.get("version", KBConfig.version)),
            public_url=kb.get("public_url", ""),
        ),
        raw=raw,
    )
