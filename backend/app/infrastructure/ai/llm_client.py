from __future__ import annotations

import json
import re
from typing import Any, Dict, List

from openai import AsyncOpenAI

from app.core.config import settings
from app.core.logger import get_logger

logger = get_logger()


class ModelResponseError(RuntimeError):
    """模型响应不符合约定格式。"""


class LLMClient:
    """异步大模型客户端。"""

    def __init__(self):
        self._client: AsyncOpenAI | None = None
        self.model = settings.OPENAI_MODEL

    def _get_client(self) -> AsyncOpenAI:
        if self._client is None:
            if not settings.OPENAI_API_KEY:
                raise RuntimeError("未配置 OPENAI_API_KEY，无法调用大模型")
            self._client = AsyncOpenAI(
                api_key=settings.OPENAI_API_KEY,
                base_url=settings.OPENAI_BASE_URL,
            )
        return self._client

    async def complete_text(
        self,
        messages: List[Dict[str, str]],
        *,
        temperature: float = 0.4,
        max_tokens: int = 2200,
    ) -> str:
        response = await self._get_client().chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        content = response.choices[0].message.content
        if not content:
            raise ModelResponseError("模型未返回文本内容")
        return content.strip()

    async def evaluate_json(
        self,
        messages: List[Dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 1600,
    ) -> Dict[str, Any]:
        content = await self.complete_text(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        payload = self._extract_json_object(content)
        score = float(payload.get("score", 0))
        suggestions = payload.get("suggestions", [])
        if isinstance(suggestions, str):
            suggestions = [suggestions]
        if not isinstance(suggestions, list):
            raise ModelResponseError("评估结果中的 suggestions 必须为数组")

        return {
            "score": min(max(score, 0), 10),
            "suggestions": [str(item).strip() for item in suggestions if str(item).strip()],
        }

    async def test_prompt_single(self, prompt: str, user_input: str) -> str:
        processed_prompt = (
            prompt.replace("{data_source}", user_input)
            if "{data_source}" in prompt
            else f"{prompt}\n\n## 输入数据\n{user_input}"
        )
        return await self.complete_text(
            [{"role": "user", "content": processed_prompt}],
            temperature=0.3,
            max_tokens=2200,
        )

    async def test_prompt_batch(
        self,
        prompt: str,
        test_set: List[Dict[str, str]],
    ) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        for item in test_set:
            generated_output = await self.test_prompt_single(
                prompt=prompt,
                user_input=item["user_input"],
            )
            results.append(
                {
                    "user_input": item["user_input"],
                    "expected_output": item["expected_output"],
                    "generated_output": generated_output,
                }
            )
        return results

    def _extract_json_object(self, content: str) -> Dict[str, Any]:
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            pass

        code_block_match = re.search(r"```(?:json)?\s*(\{[\s\S]*\})\s*```", content)
        if code_block_match:
            return json.loads(code_block_match.group(1))

        generic_match = re.search(r"(\{[\s\S]*\})", content)
        if generic_match:
            return json.loads(generic_match.group(1))

        raise ModelResponseError("无法从模型响应中解析 JSON")

