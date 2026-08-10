from __future__ import annotations

from pathlib import Path

from state_store import atomic_write_text, load_json, round_artifact_paths


def _format_list(items: object) -> str:
    values = items if isinstance(items, list) else []
    return "\n".join(f"- {item}" for item in values) or "- 无"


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
    for round_state, prompt, tests, evaluation in _completed_round_data(run_dir, task_state):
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
                    _format_list(changes.get("focus", []) if isinstance(changes, dict) else []),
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


def write_result_views(run_dir: Path, task_state: dict[str, object]) -> None:
    atomic_write_text(run_dir / "report.md", build_report(run_dir, task_state))
    completed = _completed_round_data(run_dir, task_state)
    if completed:
        atomic_write_text(run_dir / "latest-prompt.md", completed[-1][1])
    selection_path = run_dir / "selection-notes.md"
    if task_state.get("status") == "completed" and not selection_path.exists():
        atomic_write_text(selection_path, build_selection_notes(task_state))
