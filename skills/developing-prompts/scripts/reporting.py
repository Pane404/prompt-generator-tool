from __future__ import annotations

import re
from pathlib import Path

from state_store import atomic_write_text, load_json, round_artifact_paths


def _format_list(items: object) -> str:
    values = items if isinstance(items, list) else []
    return "\n".join(f"- {item}" for item in values) or "- 无"


def _format_cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").strip() or "无"


def _completed_round_data(
    run_dir: Path, task_state: dict[str, object]
) -> list[tuple[dict[str, object], str, list[dict[str, object]], dict[str, object]]]:
    completed = []
    for round_state in task_state["rounds"]:
        if round_state.get("status") != "completed":
            continue
        paths = round_artifact_paths(run_dir, int(round_state["round"]))
        prompt = paths["prompt"].read_text(encoding="utf-8").strip()
        tests = load_json(paths["tests"])
        evaluation = load_json(paths["evaluation"])
        completed.append((round_state, prompt, tests, evaluation))
    return completed


def build_report(run_dir: Path, task_state: dict[str, object]) -> str:
    completed_rounds = _completed_round_data(run_dir, task_state)
    lines = [
        "# 提示词迭代结果包",
        "",
        f"- 运行标识：`{task_state['run_id']}`",
        f"- 状态：`{task_state['status']}`",
        f"- 模型：`{task_state['model']}`",
        f"- 计划轮数：{task_state['rounds_requested']}",
        f"- 完整轮数：{task_state['completed_rounds']}",
        f"- 完成原因：`{task_state.get('completion_reason') or '执行中'}`",
        "",
        "> 评分只用于辅助比较，不代表评分最高的版本必然最适合实际业务。",
    ]
    lineage_path = run_dir / "parent-run.json"
    if lineage_path.is_file():
        lineage = load_json(lineage_path)
        if isinstance(lineage, dict):
            lines.extend(
                [
                    "",
                    f"- 派生自任务：`{lineage.get('parent_run_id', '未知')}`",
                    f"- 源任务完整轮次：{lineage.get('parent_completed_rounds', '未知')}",
                ]
            )
    if completed_rounds:
        lines.extend(
            [
                "",
                "## 轮次对比摘要",
                "",
                "| 轮次 | 辅助评分 | 实际修改 | 修改目标 | 风险数 | 补测建议数 | 下一轮聚焦 |",
                "|---:|---:|---|---|---:|---:|---|",
            ]
        )
        for round_state, _prompt, _tests, evaluation in completed_rounds:
            changes_path = round_artifact_paths(run_dir, int(round_state["round"]))[
                "changes"
            ]
            changes = load_json(changes_path) if changes_path.is_file() else {}
            focus = changes.get("focus", []) if isinstance(changes, dict) else []
            focus_text = (
                "、".join(str(item) for item in focus)
                if isinstance(focus, list)
                else "无"
            )
            if not isinstance(changes, dict) or "changed" not in changes:
                actual_changes = "变更记录缺失"
            elif changes.get("source") == "initial":
                actual_changes = "初版生成"
            elif changes["changed"]:
                actual_changes = (
                    f"新增 {changes.get('added_lines', 0)} 行 / "
                    f"删除 {changes.get('removed_lines', 0)} 行"
                )
            else:
                actual_changes = "无文本变更"
            next_focus = evaluation.get("next_round_focus", [])
            next_focus_text = (
                "、".join(str(item) for item in next_focus)
                if isinstance(next_focus, list) and next_focus
                else "无"
            )
            lines.append(
                "| {round} | {score} | {changes} | {goal} | {risks} | {tests} | {focus} |".format(
                    round=round_state["round"],
                    score=_format_cell(evaluation.get("score", "未知")),
                    changes=_format_cell(actual_changes),
                    goal=_format_cell(focus_text),
                    risks=len(evaluation.get("risks", [])),
                    tests=len(evaluation.get("additional_test_suggestions", [])),
                    focus=_format_cell(next_focus_text),
                )
            )
        lines.extend(["", "### 待业务确认事项", ""])
        review_items = []
        for round_state, _prompt, _tests, evaluation in completed_rounds:
            for field in ("boundary_conditions", "risks", "overfitting_signals"):
                values = evaluation.get(field, [])
                if isinstance(values, list):
                    review_items.extend(
                        f"第 {round_state['round']} 轮：{item}"
                        for item in values
                        if str(item).strip()
                    )
        lines.append(_format_list(review_items))
    for round_state, prompt, tests, evaluation in completed_rounds:
        lines.extend(
            [
                "",
                f"## 第 {round_state['round']} 轮",
                "",
                "### 候选提示词",
                "",
                "````markdown",
                prompt,
                "````",
            ]
        )
        if int(round_state["round"]) > 1:
            paths = round_artifact_paths(run_dir, int(round_state["round"]))
            changes = load_json(paths["changes"]) if paths["changes"].is_file() else {}
            diff_text = (
                paths["diff"].read_text(encoding="utf-8")
                if paths["diff"].is_file()
                else ""
            )
            lines.extend(
                [
                    "",
                    "### 相对上一轮的实际变更",
                    "",
                    "#### 修改焦点",
                    _format_list(
                        changes.get("focus", []) if isinstance(changes, dict) else []
                    ),
                    "",
                    "```diff",
                    diff_text or "无文本变更",
                    "```",
                ]
            )
        lines.extend(["", "### 测试结果"])
        for index, item in enumerate(tests, start=1):
            lines.extend(
                [
                    "",
                    f"#### 测试 {index}",
                    "",
                    "##### 输入",
                    "````text",
                    str(item["user_input"]),
                    "````",
                    "",
                    "##### 期望输出",
                    "````text",
                    str(item["expected_output"]),
                    "````",
                    "",
                    "##### 模型输出",
                    "````text",
                    str(item["generated_output"]),
                    "````",
                ]
            )
        lines.extend(
            [
                "",
                "### 评估",
                f"- 辅助评分：{evaluation['score']}/10",
                "",
                "#### 判断证据",
                _format_list(evaluation.get("evidence", [])),
                "",
                "#### 应保留的有效行为",
                _format_list(evaluation.get("strengths_to_preserve", [])),
                "",
                "#### 优化建议",
                _format_list(evaluation.get("suggestions", [])),
                "",
                "#### 边界条件",
                _format_list(evaluation.get("boundary_conditions", [])),
                "",
                "#### 风险",
                _format_list(evaluation.get("risks", [])),
                "",
                "#### 过拟合信号",
                _format_list(evaluation.get("overfitting_signals", [])),
                "",
                "#### 建议补充的验收测试",
                _format_list(evaluation.get("additional_test_suggestions", [])),
                "",
                "#### 下一轮聚焦",
                _format_list(evaluation.get("next_round_focus", [])),
            ]
        )
    if task_state["completed_rounds"]:
        lines.extend(
            [
                "",
                "## 最近完整候选版",
                "",
                "最近完整候选版是最后完成测试和评估的轮次，不代表自动选出的最佳版本。",
            ]
        )
    if task_state.get("last_error"):
        lines.extend(["", "## 中断信息", "", str(task_state["last_error"])])
    return "\n".join(lines).strip() + "\n"


def build_selection_notes(task_state: dict[str, object]) -> str:
    lines = [
        "# 业务选版记录",
        "",
        f"- 运行标识：`{task_state['run_id']}`",
        "- 采用轮次：待业务填写",
        "- 选择理由：待业务填写",
        "",
        "## 候选轮次",
        "",
    ]
    for round_state in task_state["rounds"]:
        if round_state.get("status") == "completed":
            lines.append(f"- [ ] 第 {round_state['round']} 轮：待评价")
    lines.extend(["", "## 未采用版本及原因", "", "待业务填写"])
    return "\n".join(lines).strip() + "\n"


def update_selection_notes(content: str, task_state: dict[str, object]) -> str:
    candidate_header = "## 候选轮次"
    next_header = "\n## 未采用版本及原因"
    candidate_start = content.find(candidate_header)
    candidate_end = content.find(next_header, candidate_start)
    if candidate_start < 0 or candidate_end < 0:
        return content

    candidate_section = content[candidate_start:candidate_end]
    existing_rounds = {
        int(value) for value in re.findall(r"第\s*(\d+)\s*轮", candidate_section)
    }
    missing_rounds = [
        int(round_state["round"])
        for round_state in task_state["rounds"]
        if round_state.get("status") == "completed"
        and int(round_state["round"]) not in existing_rounds
    ]
    if not missing_rounds:
        return content

    prefix = content[:candidate_end].rstrip()
    additions = "\n".join(f"- [ ] 第 {number} 轮：待评价" for number in missing_rounds)
    return f"{prefix}\n{additions}{content[candidate_end:]}"


def write_result_views(run_dir: Path, task_state: dict[str, object]) -> None:
    atomic_write_text(run_dir / "report.md", build_report(run_dir, task_state))
    completed = _completed_round_data(run_dir, task_state)
    if completed:
        atomic_write_text(run_dir / "latest-prompt.md", completed[-1][1])
    selection_path = run_dir / "selection-notes.md"
    if task_state.get("completed_rounds", 0):
        if selection_path.exists():
            current_notes = selection_path.read_text(encoding="utf-8")
            updated_notes = update_selection_notes(current_notes, task_state)
            if updated_notes != current_notes:
                atomic_write_text(selection_path, updated_notes)
        else:
            atomic_write_text(selection_path, build_selection_notes(task_state))
