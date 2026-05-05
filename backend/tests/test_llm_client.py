import asyncio

import pytest

from app.infrastructure.ai.llm_client import LLMClient, ModelResponseError


def test_test_prompt_single_replaces_data_source(monkeypatch):
    async def run_test():
        client = LLMClient()
        captured = {}

        async def fake_complete_text(messages, temperature=0.4, max_tokens=2200):
            captured["messages"] = messages
            return "模型输出"

        monkeypatch.setattr(client, "complete_text", fake_complete_text)

        result = await client.test_prompt_single("输入模板：{data_source}", "真实输入")

        assert result == "模型输出"
        assert captured["messages"][0]["content"] == "输入模板：真实输入"

    asyncio.run(run_test())


def test_evaluate_json_accepts_code_block_json(monkeypatch):
    async def run_test():
        client = LLMClient()

        async def fake_complete_text(messages, temperature=0.2, max_tokens=1600):
            return """```json
            {\"score\": 12, \"suggestions\": [\"补充边界 1\", \"补充边界 2\"]}
            ```"""

        monkeypatch.setattr(client, "complete_text", fake_complete_text)

        result = await client.evaluate_json([{"role": "user", "content": "评估"}])

        assert result["score"] == 10
        assert result["suggestions"] == ["补充边界 1", "补充边界 2"]

    asyncio.run(run_test())


def test_extract_json_object_raises_for_non_json_response():
    client = LLMClient()

    with pytest.raises(ModelResponseError, match="无法从模型响应中解析 JSON"):
        client._extract_json_object("这不是 JSON")
