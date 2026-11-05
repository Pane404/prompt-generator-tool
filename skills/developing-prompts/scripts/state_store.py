from __future__ import annotations

import datetime as dt
import json
from pathlib import Path


TASK_STATE_FILENAME = "task-state.json"


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(f".{path.name}.tmp")
    temp_path.write_text(content, encoding="utf-8")
    temp_path.replace(path)


def atomic_write_json(path: Path, payload: object) -> None:
    atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2))


def load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def round_directory(run_dir: Path, round_number: int) -> Path:
    return run_dir / "rounds" / f"round-{round_number:03d}"


def round_artifact_paths(run_dir: Path, round_number: int) -> dict[str, Path]:
    directory = round_directory(run_dir, round_number)
    return {
        "directory": directory,
        "state": directory / "round-state.json",
        "prompt": directory / "prompt.md",
        "tests": directory / "test-results.json",
        "evaluation": directory / "evaluation.json",
        "changes": directory / "change-set.json",
        "diff": directory / "prompt.diff",
    }


def relative_artifact_paths(round_number: int) -> dict[str, str]:
    base = f"rounds/round-{round_number:03d}"
    paths = {
        "state_file": f"{base}/round-state.json",
        "prompt_file": f"{base}/prompt.md",
        "test_results_file": f"{base}/test-results.json",
        "evaluation_file": f"{base}/evaluation.json",
        "change_set_file": f"{base}/change-set.json",
    }
    if round_number > 1:
        paths["prompt_diff_file"] = f"{base}/prompt.diff"
    return paths


def new_task_state(
    *,
    run_dir: Path,
    base_url: str,
    model: str,
    rounds: int,
    input_digest: str,
    pause_on_review_signals: bool = False,
) -> dict[str, object]:
    now = utc_now()
    return {
        "schema_version": 2,
        "run_id": run_dir.name,
        "status": "running",
        "base_url": base_url,
        "model": model,
        "input_digest": input_digest,
        "rounds_requested": rounds,
        "pause_on_review_signals": pause_on_review_signals,
        "completed_rounds": 0,
        "current_round": 0,
        "current_stage": "prepare",
        "rounds": [],
        "last_error": None,
        "completion_reason": None,
        "created_at": now,
        "updated_at": now,
    }


def load_task_state(run_dir: Path) -> dict[str, object]:
    path = run_dir / TASK_STATE_FILENAME
    if not path.is_file():
        raise ValueError(f"无法恢复：缺少 {TASK_STATE_FILENAME}")
    payload = load_json(path)
    if (
        not isinstance(payload, dict)
        or payload.get("schema_version") != 2
        or not isinstance(payload.get("rounds"), list)
    ):
        raise ValueError(f"{TASK_STATE_FILENAME} 格式不合法")
    return payload


def save_task_state(run_dir: Path, state: dict[str, object]) -> None:
    state["updated_at"] = utc_now()
    atomic_write_json(run_dir / TASK_STATE_FILENAME, state)


def get_or_create_round_state(
    run_dir: Path,
    task_state: dict[str, object],
    round_number: int,
    test_total: int,
) -> dict[str, object]:
    for item in task_state["rounds"]:
        if item.get("round") == round_number:
            return item
    now = utc_now()
    round_state: dict[str, object] = {
        "round": round_number,
        "status": "running",
        "stage": "generate",
        "test_total": test_total,
        "test_completed": 0,
        "last_error": None,
        "created_at": now,
        "updated_at": now,
        **relative_artifact_paths(round_number),
    }
    task_state["rounds"].append(round_state)
    save_round_state(run_dir, round_state)
    save_task_state(run_dir, task_state)
    return round_state


def save_round_state(run_dir: Path, round_state: dict[str, object]) -> None:
    round_state["updated_at"] = utc_now()
    path = round_artifact_paths(run_dir, int(round_state["round"]))["state"]
    atomic_write_json(path, round_state)


def update_stage(
    run_dir: Path,
    task_state: dict[str, object],
    round_state: dict[str, object],
    stage: str,
) -> None:
    round_state["stage"] = stage
    round_state["status"] = "running"
    task_state["current_round"] = round_state["round"]
    task_state["current_stage"] = stage
    task_state["status"] = "running"
    save_round_state(run_dir, round_state)
    save_task_state(run_dir, task_state)
