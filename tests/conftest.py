# -*- coding: utf-8 -*-
import json
from pathlib import Path

import pytest

from kbrag.config import load_config
from kbrag.pipeline import Pipeline
from kbrag.store import Index


@pytest.fixture(scope="session")
def cfg():
    config = load_config()
    # 测试只验证检索与降级链路，不依赖外部 API
    config.llm.enabled = False
    config.llm.api_key = ""
    return config


@pytest.fixture(scope="session")
def index(cfg):
    if not (cfg.index_dir / "manifest.json").exists():
        pytest.skip("本地索引不存在，先运行 python -m kbrag build")
    idx = Index.load(cfg)
    idx.warmup()
    return idx


@pytest.fixture(scope="session")
def pipeline(cfg, index):
    return Pipeline(cfg, index)


@pytest.fixture(scope="session")
def chunks():
    path = Path(load_config().chunks_path)
    if not path.exists():
        pytest.skip("chunks.jsonl 不存在")
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]
