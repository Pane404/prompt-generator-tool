from __future__ import annotations

import json
import math
import re

from prompt_generation import load_fixed_model_prompt
from task_inputs import RunInputs


EVALUATION_SCHEMA_VERSION = 1
EVALUATION_LIST_FIELDS = (
    "evidence",
    "strengths_to_preserve",
    "suggestions",
    "boundary_conditions",
    "risks",
    "overfitting_signals",
    "additional_test_suggestions",
    "next_round_focus",
)
EMPTY_REVIEW_MARKERS = {
    "无",
    "暂无",
    "无风险",
    "无明显风险",
    "无过拟合",
    "无明显过拟合",
    "none",
    "n/a",
    "na",
    "not applicable",
}


def build_evaluation_model_prompt(
    inputs: RunInputs,
    candidate_prompt: str,
    test_results: list[dict[str, object]],
) -> str:
    test_blocks = []
    for index, item in enumerate(test_results, start=1):
        test_blocks.append(
            f"### 测试 {index}\n"
            f"- 输入：\n{item['user_input']}\n"
            f"- 期望输出：\n{item['expected_output']}\n"
            f"- 模型输出：\n{item['generated_output']}"
        )
    return load_fixed_model_prompt("evaluation").substitute(
        business_rules=inputs.business_rules,
        core_input=inputs.core_input,
        expected_output=inputs.expected_output,
        current_prompt=candidate_prompt,
        test_results="\n\n".join(test_blocks),
        review_notes=inputs.review_notes or "（无新增业务复核反馈）",
    )


def _extract_json_object(content: str) -> dict[str, object]:
    try:
        payload = json.loads(content)
    except json.JSONDecodeError:
        match = re.search(r"```(?:json)?\s*(\{[\s\S]*\})\s*```", content)
        if not match:
            match = re.search(r"(\{[\s\S]*\})", content)
        if not match:
            raise ValueError("模型评估结果中没有可解析的 JSON 对象")
        payload = json.loads(match.group(1))
    if not isinstance(payload, dict):
        raise ValueError("模型评估结果必须是 JSON 对象")
    return payload


def _normalize_string_list(
    value: object,
    field_name: str,
    *,
    limit: int | None = None,
    drop_empty_markers: bool = False,
) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        raise ValueError(f"评估字段 {field_name} 必须是数组")
    normalized = [str(item).strip() for item in value if str(item).strip()]
    if drop_empty_markers:
        normalized = [
            item
            for item in normalized
            if item.lower().rstrip("。.!！") not in EMPTY_REVIEW_MARKERS
        ]
    return normalized[:limit] if limit is not None else normalized


def _normalize_evaluation(payload: dict[str, object]) -> dict[str, object]:
    try:
        if isinstance(payload.get("score"), bool):
            raise ValueError("score 不能是布尔值")
        score = float(payload["score"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("评估结果缺少有效 score") from exc
    if not math.isfinite(score):
        raise ValueError("评估结果缺少有限数值 score")
    return {
        "schema_version": EVALUATION_SCHEMA_VERSION,
        "score": min(max(score, 0.0), 10.0),
        "evidence": _normalize_string_list(payload.get("evidence", []), "evidence"),
        "strengths_to_preserve": _normalize_string_list(
            payload.get("strengths_to_preserve", []), "strengths_to_preserve"
        ),
        "suggestions": _normalize_string_list(
            payload.get("suggestions", []), "suggestions"
        ),
        "boundary_conditions": _normalize_string_list(
            payload.get("boundary_conditions", []),
            "boundary_conditions",
            drop_empty_markers=True,
        ),
        "risks": _normalize_string_list(
            payload.get("risks", []), "risks", drop_empty_markers=True
        ),
        "overfitting_signals": _normalize_string_list(
            payload.get("overfitting_signals", []),
            "overfitting_signals",
            drop_empty_markers=True,
        ),
        "additional_test_suggestions": _normalize_string_list(
            payload.get("additional_test_suggestions", []),
            "additional_test_suggestions",
        ),
        "next_round_focus": _normalize_string_list(
            payload.get("next_round_focus", []), "next_round_focus", limit=3
        ),
    }


def parse_evaluation(content: str) -> dict[str, object]:
    return _normalize_evaluation(_extract_json_object(content))


def normalize_saved_evaluation(payload: object) -> dict[str, object] | None:
    if not isinstance(payload, dict):
        return None
    if payload.get("schema_version") != EVALUATION_SCHEMA_VERSION:
        return None
    if any(
        field not in payload or not isinstance(payload[field], list)
        for field in EVALUATION_LIST_FIELDS
    ):
        return None
    try:
        return _normalize_evaluation(payload)
    except ValueError:
        return None


def evaluate_round(
    inputs: RunInputs,
    candidate_prompt: str,
    test_results: list[dict[str, object]],
    client: object,
) -> dict[str, object]:
    model_prompt = build_evaluation_model_prompt(inputs, candidate_prompt, test_results)
    return parse_evaluation(
        client.complete(model_prompt, temperature=0.2, max_tokens=1600)
    )
