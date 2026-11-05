from __future__ import annotations

import json
import re
from pathlib import Path
from string import Template

from task_inputs import RunInputs, TestCase


REQUIRED_SECTIONS = ("角色", "任务目标", "数据源", "任务要求", "输出格式")
MODEL_PROMPT_DIR = Path(__file__).resolve().parents[1] / "assets" / "model-prompts"


def load_fixed_model_prompt(name: str) -> Template:
    path = MODEL_PROMPT_DIR / f"{name}.md"
    if not path.is_file():
        raise ValueError(f"缺少固定模型提示词：{path.name}")
    return Template(path.read_text(encoding="utf-8"))


def build_initial_model_prompt(inputs: RunInputs) -> str:
    return load_fixed_model_prompt("initial").substitute(
        business_rules=inputs.business_rules,
        core_input=inputs.core_input,
        expected_output=inputs.expected_output,
        batch_examples_section=_format_batch_examples(inputs.test_cases),
        review_notes=inputs.review_notes or "（无新增业务复核反馈）",
    )


def _format_batch_examples(test_cases: list[TestCase]) -> str:
    if not test_cases:
        return ""
    blocks = [
        "<批量样例>",
        "## 批量测试样例",
        "以下样例全部用于首轮设计，但不得把具体输入写死进候选提示词：",
    ]
    for index, item in enumerate(test_cases, start=1):
        blocks.append(
            f"### 样例 {index}\n"
            f"- 输入：\n{item.user_input}\n"
            f"- 期望输出：\n{item.expected_output}"
        )
    blocks.append("</批量样例>")
    return "\n\n".join(blocks)


def build_optimization_model_prompt(
    inputs: RunInputs,
    previous_prompt: str,
    test_results: list[dict[str, object]],
    evaluation: dict[str, object],
) -> str:
    model_test_results = [
        {
            key: item[key]
            for key in ("index", "user_input", "expected_output", "generated_output")
            if key in item
        }
        for item in test_results
    ]
    model_evaluation = {
        key: value for key, value in evaluation.items() if key != "artifact_digest"
    }
    return load_fixed_model_prompt("optimization").substitute(
        business_rules=inputs.business_rules,
        core_input=inputs.core_input,
        expected_output=inputs.expected_output,
        current_prompt=previous_prompt,
        test_results=json.dumps(model_test_results, ensure_ascii=False, indent=2),
        evaluation=json.dumps(model_evaluation, ensure_ascii=False, indent=2),
        review_notes=inputs.review_notes or "（无新增业务复核反馈）",
    )


def validate_candidate_prompt(prompt: str) -> list[str]:
    issues: list[str] = []
    section_matches: dict[str, re.Match[str]] = {}
    all_matches: list[tuple[str, re.Match[str]]] = []
    for section in REQUIRED_SECTIONS:
        pattern = re.compile(rf"^\s*#+\s*{section}\s*[:：]?\s*$", re.MULTILINE)
        matches = list(pattern.finditer(prompt))
        if not matches:
            issues.append(f"缺少章节：{section}")
        else:
            section_matches[section] = matches[0]
            all_matches.extend((section, match) for match in matches)
            if len(matches) > 1:
                issues.append(f"章节重复：{section}")

    all_matches.sort(key=lambda item: item[1].start())
    for section, match in section_matches.items():
        following_starts = [
            other.start() for _, other in all_matches if other.start() > match.start()
        ]
        body_end = min(following_starts, default=len(prompt))
        if not prompt[match.end() : body_end].strip():
            issues.append(f"章节内容不能为空：{section}")

    if len(section_matches) == len(REQUIRED_SECTIONS) and not any(
        issue.startswith("章节重复：") for issue in issues
    ):
        actual_order = sorted(
            REQUIRED_SECTIONS, key=lambda item: section_matches[item].start()
        )
        if tuple(actual_order) != REQUIRED_SECTIONS:
            issues.append("章节顺序必须为：角色、任务目标、数据源、任务要求、输出格式")

    placeholder_count = prompt.count("{data_source}")
    if placeholder_count == 0:
        issues.append("缺少字面量占位符 {data_source}")
    elif placeholder_count != 1:
        issues.append("字面量占位符 {data_source} 必须且只能出现一次")
    elif "数据源" in section_matches:
        placeholder_position = prompt.index("{data_source}")
        data_match = section_matches["数据源"]
        following_starts = [
            match.start()
            for _, match in all_matches
            if match.start() > data_match.start()
        ]
        data_end = min(following_starts, default=len(prompt))
        if not data_match.end() <= placeholder_position < data_end:
            issues.append("字面量占位符 {data_source} 必须位于“数据源”章节")
    return issues


def _strip_outer_code_fence(content: str) -> str:
    match = re.fullmatch(r"\s*```(?:markdown)?\s*([\s\S]*?)\s*```\s*", content)
    return match.group(1).strip() if match else content.strip()


def generate_valid_candidate(
    model_prompt: str,
    client: object,
    *,
    validation_retries: int = 2,
) -> str:
    current_prompt = model_prompt
    for attempt in range(validation_retries + 1):
        candidate = _strip_outer_code_fence(
            client.complete(current_prompt, temperature=0.45, max_tokens=2200)
        )
        issues = validate_candidate_prompt(candidate)
        if not issues:
            return candidate
        if attempt >= validation_retries:
            raise ValueError(f"候选提示词结构校验失败：{'；'.join(issues)}")
        current_prompt = load_fixed_model_prompt("repair").substitute(
            original_request=model_prompt,
            validation_issues="\n".join(f"- {issue}" for issue in issues),
        )
    raise AssertionError("不可达分支")
