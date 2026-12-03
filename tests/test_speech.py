# -*- coding: utf-8 -*-
from kbrag.prompt import system_prompt
from kbrag.text import text_for_speech


def test_speech_text_strips_markup_and_code():
    source = (
        "**结论**：先做检索，再做校验 [1]。分类 › 条目\n\n"
        "```python\nprint('secret')\n```\n\n"
        "| 步骤 | 动作 |\n| --- | --- |\n| 1 | 检索 |"
    )
    spoken = text_for_speech(source)
    assert "结论" in spoken
    assert "[1]" not in spoken
    assert "```" not in spoken
    assert "secret" not in spoken
    assert "|" not in spoken
    assert "›" not in spoken


def test_speech_text_is_bounded():
    spoken = text_for_speech("这是一句用来测试长度的话。" * 200)
    assert 0 < len(spoken) <= 420
    assert spoken.endswith("。")


def test_gentle_prompt_is_appended():
    gentle = system_prompt("知识库", "2026-11", "gentle")
    neutral = system_prompt("知识库", "2026-11", "neutral")
    assert "温和" in gentle
    assert "温和" not in neutral
    assert "JSON" in gentle
