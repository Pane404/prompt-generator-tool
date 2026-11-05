from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path


INPUT_FILES = (
    "business-rules.md",
    "core-input.md",
    "expected-output.md",
    "test-cases.xlsx",
)


def _load_task_state(run_dir: Path) -> dict[str, object]:
    path = run_dir / "task-state.json"
    if not path.is_file():
        raise ValueError(f"源任务缺少 task-state.json：{run_dir}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError("源任务的 task-state.json 无法解析") from exc
    if not isinstance(payload, dict):
        raise ValueError("源任务的 task-state.json 格式不合法")
    completed_rounds = payload.get("completed_rounds")
    run_id = payload.get("run_id")
    if (
        not isinstance(run_id, str)
        or isinstance(completed_rounds, bool)
        or not isinstance(completed_rounds, int)
        or completed_rounds < 1
    ):
        raise ValueError("源任务至少需要有一轮完整结果才能派生")
    return payload


def fork_prompt_run(
    *,
    source_run_dir: Path,
    target_run_dir: Path,
    review_notes_file: Path,
) -> dict[str, object]:
    source_run_dir = source_run_dir.resolve()
    target_run_dir = target_run_dir.resolve()
    review_notes_file = review_notes_file.resolve()
    if source_run_dir == target_run_dir:
        raise ValueError("派生任务目录不能与源任务相同")
    if not review_notes_file.is_file():
        raise ValueError(f"缺少业务复核反馈文件：{review_notes_file.name}")
    review_notes = review_notes_file.read_text(encoding="utf-8").strip()
    if not review_notes:
        raise ValueError("业务复核反馈文件不能为空")
    if target_run_dir.exists():
        raise ValueError(f"目标任务目录已存在：{target_run_dir}")

    source_state = _load_task_state(source_run_dir)
    for filename in INPUT_FILES[:3]:
        path = source_run_dir / filename
        if not path.is_file() or not path.read_text(encoding="utf-8").strip():
            raise ValueError(f"源任务缺少有效输入：{filename}")
    prior_notes_path = source_run_dir / "review-notes.md"
    if prior_notes_path.is_file():
        prior_notes = prior_notes_path.read_text(encoding="utf-8").strip()
        if prior_notes:
            review_notes = (
                f"{prior_notes}\n\n"
                f"## 新增业务复核反馈（源任务：{source_state['run_id']}）\n\n"
                f"{review_notes}"
            )
    target_run_dir.mkdir(parents=True)
    for filename in INPUT_FILES:
        source_path = source_run_dir / filename
        if source_path.is_file():
            shutil.copy2(source_path, target_run_dir / filename)

    metadata = {
        "schema_version": 1,
        "parent_run_id": source_state["run_id"],
        "parent_completed_rounds": source_state["completed_rounds"],
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    (target_run_dir / "review-notes.md").write_text(
        review_notes + "\n", encoding="utf-8"
    )
    (target_run_dir / "parent-run.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return metadata


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="从已有提示词任务派生带业务反馈的新任务。"
    )
    parser.add_argument(
        "--source-run-dir", type=Path, required=True, help="已有结果包目录"
    )
    parser.add_argument(
        "--target-run-dir", type=Path, required=True, help="新结果包目录"
    )
    parser.add_argument(
        "--review-notes-file", type=Path, required=True, help="业务复核反馈文件"
    )
    return parser


def main() -> int:
    args = build_argument_parser().parse_args()
    try:
        metadata = fork_prompt_run(
            source_run_dir=args.source_run_dir,
            target_run_dir=args.target_run_dir,
            review_notes_file=args.review_notes_file,
        )
    except (OSError, ValueError) as exc:
        print(f"派生任务失败：{exc}")
        return 1
    print(
        f"已创建派生任务：{args.target_run_dir.resolve()} "
        f"（源任务 {metadata['parent_run_id']}）"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
