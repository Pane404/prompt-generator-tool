from __future__ import annotations

import re


class PromptValidationError(ValueError):
    """生成的提示词不满足结构要求。"""


REQUIRED_SECTIONS = (
    "角色",
    "任务目标",
    "数据源",
    "任务要求",
    "输出格式",
)


def validate_prompt_structure(prompt: str) -> list[str]:
    """验证提示词是否满足结构要求。"""

    issues: list[str] = []
    for section in REQUIRED_SECTIONS:
        pattern = re.compile(rf"^\s*#+\s*{section}\s*[:：]?\s*$", re.MULTILINE)
        if not pattern.search(prompt):
            issues.append(f"缺少章节：{section}")

    if "{data_source}" not in prompt:
        issues.append("缺少字面量占位符 {data_source}")

    return issues

