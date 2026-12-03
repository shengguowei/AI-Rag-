"""FastAPI 服务：静态前端 + /api/ask。"""
from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import Config
from .guard import Guard
from .llm import LLMError
from .pipeline import Pipeline

EXAMPLES = [
    "pgvector 在百万级数据以内够用吗？",
    "RAG 和微调怎么选？",
    "幻觉治理的五道闸门是什么？",
    "Docker 数据卷怎么持久化？",
    "中文 Embedding 模型怎么选？",
    "提示缓存为什么要求前缀完全一致？",
]


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    category: str | None = None
    level: str | None = None
    mode: Literal["hybrid", "bm25", "dense"] = "hybrid"
    tone: Literal["gentle", "neutral"] = "gentle"
    k: int | None = Field(default=None, ge=1, le=12)


class LLMSettingsRequest(BaseModel):
    base_url: str = Field(min_length=8, max_length=300)
    model: str = Field(min_length=1, max_length=100)
    api_key: str | None = Field(default=None, max_length=300)


def save_llm_env(path, *, base_url: str, model: str, api_key: str) -> bool:
    """把设置写回本地 .env；Docker 容器只读或不挂载时返回 False。"""
    managed = {"LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY"}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        kept = []
        for line in lines:
            key = line.split("=", 1)[0].strip()
            if key not in managed:
                kept.append(line)
        if kept and kept[-1].strip():
            kept.append("")
        kept.extend([
            "# LLM settings saved from web UI",
            f"LLM_BASE_URL={base_url}",
            f"LLM_MODEL={model}",
            f"LLM_API_KEY={api_key}",
        ])
        path.write_text("\n".join(kept) + "\n", encoding="utf-8")
        return True
    except OSError as exc:
        print(f"[server] 保存 .env 失败（仅内存生效）: {exc}")
        return False


def create_app(cfg: Config, *, build_if_missing: bool = True) -> FastAPI:
    web_dir = cfg.root / "web"

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        print("[server] 加载索引（首次会自动构建，约 5-10 分钟）…")
        pipe = await asyncio.to_thread(Pipeline.load, cfg, build_if_missing=build_if_missing)
        app.state.pipe = pipe
        await asyncio.to_thread(pipe.index.warmup)
        stats = pipe.index.stats()
        categories = pipe.index.categories()
        chars = sum(len(c.text) for c in pipe.index.chunks)
        eval_report = None
        eval_path = cfg.root / "eval" / "report.json"
        if eval_path.exists():
            try:
                eval_report = json.loads(eval_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                eval_report = None
        app.state.meta = {
            "kb": {
                "title": cfg.kb.title,
                "version": cfg.kb.version,
                "public_url": cfg.kb.public_url,
            },
            "stats": {
                "chunks": stats["chunks"],
                "topics": stats["topics"],
                "categories": stats["categories"],
                "chars": chars,
                "by_type": dict(stats["by_type"]),
                "built_at": stats["manifest"].get("built_at"),
                "build_seconds": stats["manifest"].get("build_seconds"),
            },
            "categories": categories,
            "levels": ["入门", "进阶", "实战"],
            "llm": {"ready": pipe.llm.ready, "model": cfg.llm.model if pipe.llm.ready else None},
            "examples": EXAMPLES,
            "eval": eval_report,
            "voice": {
                "tone": "gentle",
                "asr": "browser",
                "tts": "browser",
            },
            "threshold": {
                "dense": cfg.retrieval.abstain_dense,
                "bm25": cfg.retrieval.abstain_bm25,
                "rrf": cfg.retrieval.abstain_rrf,
            },
            "auth_required": bool(cfg.security.demo_token),
            "demo_mode": os.getenv("DEMO_MODE") == "1",
        }
        print(f"[server] ready · {stats['chunks']} chunks · LLM {'on' if pipe.llm.ready else 'off'}")
        yield

    demo_mode = os.getenv("DEMO_MODE") == "1"
    disable_docs = cfg.security.disable_docs or demo_mode
    app = FastAPI(
        title=f"{cfg.kb.title} RAG",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None if disable_docs else "/docs",
        redoc_url=None if disable_docs else "/redoc",
        openapi_url=None if disable_docs else "/openapi.json",
    )
    app.state.guard = Guard(cfg)
    app.mount("/static", StaticFiles(directory=str(web_dir)), name="static")

    @app.middleware("http")
    async def guard_middleware(request: Request, call_next):
        denied = app.state.guard.check(request)
        if denied is not None:
            return denied
        return await call_next(request)

    @app.get("/")
    async def index():
        return FileResponse(web_dir / "index.html")

    @app.get("/api/meta")
    async def meta():
        return app.state.meta

    @app.get("/api/health")
    async def health():
        return {"ok": True, "chunks": app.state.meta["stats"]["chunks"]}

    @app.get("/api/settings")
    async def get_settings():
        llm = app.state.pipe.llm
        key = llm.cfg.api_key or ""
        return {
            "base_url": llm.cfg.base_url,
            "model": llm.cfg.model,
            "ready": llm.ready,
            "has_key": bool(key),
            "key_hint": key[-4:] if key else "",
        }

    @app.post("/api/settings/llm")
    async def set_llm_settings(req: LLMSettingsRequest):
        base = req.base_url.strip().rstrip("/")
        model = req.model.strip()
        key = (req.api_key or "").strip() or app.state.pipe.llm.cfg.api_key
        if not base.startswith(("http://", "https://")):
            raise HTTPException(status_code=400, detail={"kind": "config", "message": "Base URL 必须以 http:// 或 https:// 开头"})
        if not model:
            raise HTTPException(status_code=400, detail={"kind": "config", "message": "模型名不能为空"})
        if not key:
            raise HTTPException(status_code=400, detail={"kind": "config", "message": "API Key 不能为空"})

        try:
            tested = await asyncio.to_thread(
                app.state.pipe.llm.test_connection,
                base_url=base,
                model=model,
                api_key=key,
            )
        except LLMError as exc:
            raise HTTPException(status_code=400, detail={"kind": exc.kind, "message": str(exc)}) from exc

        app.state.pipe.llm.update(base_url=base, model=model, api_key=key)
        persisted = save_llm_env(cfg.env_file, base_url=base, model=model, api_key=key)
        app.state.meta["llm"] = {"ready": True, "model": model}
        return {
            "ok": True,
            "base_url": base,
            "model": model,
            "key_hint": key[-4:],
            "latency_ms": tested["latency_ms"],
            "reply": tested["reply"],
            "usage": tested["usage"],
            "persisted": persisted,
            "message": "连接成功，已切换当前模型" + ("，并写入 .env" if persisted else "（仅当前进程生效）"),
        }

    @app.post("/api/ask")
    async def ask(req: AskRequest):
        if not req.question.strip():
            raise HTTPException(status_code=400, detail="问题不能为空")
        try:
            result = await asyncio.to_thread(
                app.state.pipe.ask,
                req.question.strip(),
                category=req.category,
                level=req.level,
                mode=req.mode,
                k=req.k,
                tone=req.tone,
            )
            return result
        except Exception as exc:  # 不把内部堆栈暴露给前端
            print(f"[server] ask failed: {type(exc).__name__}: {exc}")
            raise HTTPException(status_code=500, detail="检索或生成失败，请查看服务端日志") from exc

    return app
