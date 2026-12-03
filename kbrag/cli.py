"""命令行入口：export / build / ask / serve / eval。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import load_config


def _print_json(data) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_export(args) -> int:
    from .export import export

    stats = export(load_config(args.config))
    _print_json(stats)
    return 0


def cmd_build(args) -> int:
    from .store import Index

    cfg = load_config(args.config)
    if args.force:
        for name in ("manifest.json", "vectors.npy", "bm25.pkl"):
            path = cfg.index_dir / name
            if path.exists():
                path.unlink()
    index = Index.build(cfg)
    print(json.dumps(index.manifest, ensure_ascii=False, indent=2))
    return 0


def cmd_ask(args) -> int:
    from .pipeline import Pipeline

    cfg = load_config(args.config)
    pipe = Pipeline.load(cfg)
    result = pipe.ask(args.question, category=args.category, level=args.level, mode=args.mode)
    if args.json:
        _print_json(result)
        return 0
    print(f"\n问题：{result['question']}\n")
    print(result["answer"])
    if result.get("citations"):
        print("\n出处：")
        for cite in result["citations"]:
            print(f"  [{cite['n']}] {cite['title_path']}")
    checks = result.get("checks", {})
    print(f"\n模式：{result['mode']} · 校验：{'通过' if checks.get('passed') else '有告警'}")
    if checks.get("errors"):
        print("  问题：" + "；".join(checks["errors"]))
    return 0


def cmd_serve(args) -> int:
    import uvicorn

    from .server import create_app

    cfg = load_config(args.config)
    app = create_app(cfg, build_if_missing=not args.no_build)
    uvicorn.run(app, host=args.host or cfg.server.host, port=args.port or cfg.server.port,
                log_level="info")
    return 0


def cmd_eval(args) -> int:
    from .evaluate import run_eval

    cfg = load_config(args.config)
    report = run_eval(cfg, limit=args.limit, with_answers=args.with_answers,
                      judge=args.judge)
    _print_json(report)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kbrag", description="AI 知识库本地 RAG Demo")
    parser.add_argument("--config", default=None, help="配置文件路径")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("export", help="从知识库源码导出 chunks.jsonl")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("build", help="构建向量 + BM25 索引")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("ask", help="命令行提问")
    p.add_argument("question")
    p.add_argument("--json", action="store_true")
    p.add_argument("--mode", default="hybrid", choices=["hybrid", "bm25", "dense"])
    p.add_argument("--category", default=None)
    p.add_argument("--level", default=None)
    p.set_defaults(func=cmd_ask)

    p = sub.add_parser("serve", help="启动 Web Demo")
    p.add_argument("--host", default=None)
    p.add_argument("--port", type=int, default=None)
    p.add_argument("--no-build", action="store_true", help="索引缺失时不自动构建")
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("eval", help="运行检索/回答评测")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--with-answers", action="store_true", help="同时评测回答（需要 LLM Key）")
    p.add_argument("--judge", action="store_true", help="用同模型对回答做支持性审核（仅筛查）")
    p.set_defaults(func=cmd_eval)
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
