from __future__ import annotations

# ruff: noqa: E402

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path
from typing import Callable


SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from batch_testing import render_test_prompt as render_test_prompt
from batch_testing import prompt_digest, run_test_batch
from iteration_artifacts import write_round_change_artifacts
from model_runtime import (
    OpenAICompatibleClient,
    RuntimeConfig as RuntimeConfig,
    build_http_opener,
    default_runtime_config_path as default_runtime_config_path,
    load_runtime_config,
)
from prompt_generation import (
    REQUIRED_SECTIONS as REQUIRED_SECTIONS,
    build_initial_model_prompt,
    build_optimization_model_prompt,
    generate_valid_candidate,
    load_fixed_model_prompt as load_fixed_model_prompt,
    validate_candidate_prompt,
)
from reporting import build_report as build_report
from reporting import write_result_views
from round_evaluation import (
    EMPTY_REVIEW_MARKERS,
    build_evaluation_model_prompt as build_evaluation_model_prompt,
    evaluate_round,
    normalize_saved_evaluation,
    parse_evaluation as parse_evaluation,
)
from state_store import (
    TASK_STATE_FILENAME,
    atomic_write_json,
    atomic_write_text,
    get_or_create_round_state,
    load_json,
    load_task_state,
    new_task_state,
    round_artifact_paths,
    save_round_state,
    save_task_state,
    update_stage,
    utc_now,
)
from task_inputs import (
    RunInputs as RunInputs,
    TestCase,
    compute_input_digest,
    load_excel_test_cases as load_excel_test_cases,
    load_run_inputs,
)


DEFAULT_ROUNDS = 5


def _resolve_rounds(
    rounds: int | None, task_state: dict[str, object] | None = None
) -> int:
    requested = rounds
    if requested is None:
        requested = (
            task_state.get("rounds_requested", DEFAULT_ROUNDS)
            if task_state is not None
            else DEFAULT_ROUNDS
        )
    if (
        isinstance(requested, bool)
        or not isinstance(requested, int)
        or not 1 <= requested <= 10
    ):
        raise ValueError("轮数必须在 1 到 10 之间")
    return requested


def _has_meaningful_signal(values: object) -> bool:
    if not isinstance(values, list):
        return False
    for item in values:
        text = str(item).strip()
        if not text:
            continue
        normalized = text.lower().rstrip("。.!！")
        if normalized not in EMPTY_REVIEW_MARKERS:
            return True
    return False


def _build_test_cases(inputs: RunInputs) -> list[TestCase]:
    core_case = TestCase(
        user_input=inputs.core_input, expected_output=inputs.expected_output
    )
    cases = [core_case]
    seen = {(core_case.user_input, core_case.expected_output)}
    for item in inputs.test_cases:
        key = (item.user_input, item.expected_output)
        if key in seen:
            continue
        seen.add(key)
        cases.append(item)
    return cases


def _load_previous_round(
    run_dir: Path, round_number: int
) -> tuple[str, list[dict[str, object]]]:
    paths = round_artifact_paths(run_dir, round_number)
    try:
        prompt = paths["prompt"].read_text(encoding="utf-8").strip()
        tests = load_json(paths["tests"])
    except (OSError, ValueError) as exc:
        raise ValueError(f"第 {round_number} 轮完整产物缺失，无法继续优化") from exc
    if (
        validate_candidate_prompt(prompt)
        or not isinstance(tests, list)
        or not tests
        or any(
            not isinstance(item, dict)
            or item.get("status") != "completed"
            or not all(
                isinstance(item.get(field), str)
                for field in ("user_input", "expected_output", "generated_output")
            )
            or not item["generated_output"].strip()
            or item.get("prompt_digest", prompt_digest(prompt)) != prompt_digest(prompt)
            for item in tests
        )
    ):
        raise ValueError(f"第 {round_number} 轮产物格式不合法")
    return prompt, tests


def _load_optional_json(path: Path) -> object:
    try:
        return load_json(path)
    except (FileNotFoundError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def _ensure_evaluation(
    path: Path,
    inputs: RunInputs,
    prompt: str,
    tests: list[dict[str, object]],
    client: object,
) -> dict[str, object]:
    evidence = json.dumps([prompt, tests], ensure_ascii=False, sort_keys=True)
    digest = sha256(evidence.encode("utf-8")).hexdigest()
    saved = _load_optional_json(path)
    evaluation = normalize_saved_evaluation(saved)
    if not isinstance(saved, dict) or saved.get("artifact_digest") != digest:
        evaluation = None
    if evaluation is None:
        evaluation = evaluate_round(inputs, prompt, tests, client)
    evaluation["artifact_digest"] = digest
    atomic_write_json(path, evaluation)
    return evaluation


def _load_existing_tests(path: Path) -> list[dict[str, object]]:
    payload = _load_optional_json(path)
    if not isinstance(payload, list):
        return []
    return payload


def _notify_progress(
    callback: Callable[[dict[str, object]], None] | None,
    *,
    round_number: int,
    rounds: int,
    stage: str,
    completed: int | None = None,
    total: int | None = None,
) -> None:
    if callback is None:
        return
    event: dict[str, object] = {
        "round": round_number,
        "rounds": rounds,
        "stage": stage,
    }
    if completed is not None:
        event["completed"] = completed
    if total is not None:
        event["total"] = total
    callback(event)


def _write_failure_views(run_dir: Path, task_state: dict[str, object]) -> None:
    try:
        write_result_views(run_dir, task_state)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"报告暂未更新，请以 task-state.json 为准：{exc}", file=sys.stderr)


def _has_review_signals(evaluation: dict[str, object]) -> bool:
    for field in ("risks", "overfitting_signals"):
        if _has_meaningful_signal(evaluation.get(field)):
            return True
    uncertain_markers = ("待确认", "未覆盖", "不明确", "冲突", "缺失", "未知")
    boundaries = evaluation.get("boundary_conditions")
    if isinstance(boundaries, list):
        return any(
            any(marker in str(item) for marker in uncertain_markers)
            for item in boundaries
            if str(item).strip()
        )
    return False


def execute_workflow(
    *,
    run_dir: Path,
    base_url: str,
    model: str,
    rounds: int | None,
    client: object,
    resume: bool,
    test_concurrency: int = 3,
    pause_on_review_signals: bool | None = None,
    on_progress: Callable[[dict[str, object]], None] | None = None,
) -> dict[str, object]:
    if test_concurrency < 1 or test_concurrency > 3:
        raise ValueError("测试并发数必须在 1 到 3 之间")

    run_dir = run_dir.resolve()
    inputs = load_run_inputs(run_dir)
    input_digest = compute_input_digest(run_dir)
    test_cases = _build_test_cases(inputs)
    state_path = run_dir / TASK_STATE_FILENAME

    if resume:
        task_state = load_task_state(run_dir)
        rounds = _resolve_rounds(rounds, task_state)
        stored_pause = task_state.get("pause_on_review_signals", False)
        if not isinstance(stored_pause, bool):
            raise ValueError("任务状态中的暂停策略格式不合法")
        effective_pause_on_review_signals = (
            stored_pause if pause_on_review_signals is None else pause_on_review_signals
        )
        if task_state.get("base_url") != base_url or task_state.get("model") != model:
            raise ValueError("恢复执行时 base_url 和 model 必须与任务状态一致")
        if task_state.get("input_digest") != input_digest:
            raise ValueError("无法恢复：输入文档已发生变化，请创建新的运行目录")
        completed_rounds = int(task_state["completed_rounds"])
        if rounds < completed_rounds:
            raise ValueError(
                f"恢复目标轮数 {rounds} 不能小于已完成轮数 {completed_rounds}"
            )
        task_state["rounds_requested"] = rounds
        task_state["pause_on_review_signals"] = effective_pause_on_review_signals
        task_state["status"] = "running"
        task_state["last_error"] = None
        task_state["completion_reason"] = None
        save_task_state(run_dir, task_state)
    else:
        rounds = _resolve_rounds(rounds)
        effective_pause_on_review_signals = bool(pause_on_review_signals)
        if state_path.exists():
            raise ValueError(
                f"运行目录已存在 {TASK_STATE_FILENAME}；请使用 --resume 或新目录"
            )
        task_state = new_task_state(
            run_dir=run_dir,
            base_url=base_url,
            model=model,
            rounds=rounds,
            input_digest=input_digest,
            pause_on_review_signals=effective_pause_on_review_signals,
        )
        save_task_state(run_dir, task_state)

    current_round_state: dict[str, object] | None = None
    converged = False
    try:
        completed = int(task_state["completed_rounds"])
        if resume:
            # Repair evaluations even when no additional iteration was requested.
            for number in range(1, completed + 1):
                prompt, tests = _load_previous_round(run_dir, number)
                _ensure_evaluation(
                    round_artifact_paths(run_dir, number)["evaluation"],
                    inputs,
                    prompt,
                    tests,
                    client,
                )
        for round_number in range(completed + 1, rounds + 1):
            current_round_state = get_or_create_round_state(
                run_dir, task_state, round_number, len(test_cases)
            )
            current_round_state["last_error"] = None
            paths = round_artifact_paths(run_dir, round_number)

            previous_prompt: str | None = None
            previous_evaluation: dict[str, object] | None = None
            previous_tests: list[dict[str, object]] = []
            if round_number > 1:
                previous_prompt, previous_tests = _load_previous_round(
                    run_dir, round_number - 1
                )
                previous_paths = round_artifact_paths(run_dir, round_number - 1)
                previous_evaluation = _ensure_evaluation(
                    previous_paths["evaluation"],
                    inputs,
                    previous_prompt,
                    previous_tests,
                    client,
                )

            update_stage(run_dir, task_state, current_round_state, "generate")
            _notify_progress(
                on_progress,
                round_number=round_number,
                rounds=rounds,
                stage="generate",
            )
            focus = (
                list(previous_evaluation.get("next_round_focus", []))
                if previous_evaluation
                else []
            )
            if previous_prompt is not None and not focus:
                candidate_prompt = previous_prompt
                atomic_write_text(paths["prompt"], candidate_prompt)
            elif paths["prompt"].is_file():
                candidate_prompt = paths["prompt"].read_text(encoding="utf-8").strip()
                issues = validate_candidate_prompt(candidate_prompt)
                if issues:
                    candidate_prompt = ""
            else:
                candidate_prompt = ""
            if not candidate_prompt:
                if round_number == 1:
                    generation_prompt = build_initial_model_prompt(inputs)
                else:
                    generation_prompt = build_optimization_model_prompt(
                        inputs,
                        previous_prompt,
                        previous_tests,
                        previous_evaluation,
                    )
                candidate_prompt = generate_valid_candidate(generation_prompt, client)
                atomic_write_text(paths["prompt"], candidate_prompt)
            write_round_change_artifacts(
                run_dir,
                round_number,
                candidate_prompt,
                previous_prompt=previous_prompt,
                focus=focus,
            )

            update_stage(run_dir, task_state, current_round_state, "test")
            existing_results = _load_existing_tests(paths["tests"])

            def save_test_progress(results: list[dict[str, object]]) -> None:
                atomic_write_json(paths["tests"], results)
                current_round_state["test_completed"] = sum(
                    item.get("status") == "completed" for item in results
                )
                save_round_state(run_dir, current_round_state)
                save_task_state(run_dir, task_state)
                _notify_progress(
                    on_progress,
                    round_number=round_number,
                    rounds=rounds,
                    stage="test",
                    completed=int(current_round_state["test_completed"]),
                    total=len(test_cases),
                )

            test_results = run_test_batch(
                candidate_prompt,
                test_cases,
                client,
                max_workers=test_concurrency,
                existing_results=existing_results,
                on_progress=save_test_progress,
            )
            atomic_write_json(paths["tests"], test_results)
            current_round_state["test_completed"] = len(test_results)

            update_stage(run_dir, task_state, current_round_state, "evaluate")
            _notify_progress(
                on_progress,
                round_number=round_number,
                rounds=rounds,
                stage="evaluate",
            )
            evaluation = _ensure_evaluation(
                paths["evaluation"], inputs, candidate_prompt, test_results, client
            )
            _notify_progress(
                on_progress,
                round_number=round_number,
                rounds=rounds,
                stage="evaluation_complete",
            )

            current_round_state["status"] = "completed"
            current_round_state["stage"] = "complete"
            current_round_state["completed_at"] = utc_now()
            current_round_state["last_error"] = None
            task_state["completed_rounds"] = round_number
            task_state["current_round"] = round_number
            task_state["current_stage"] = "complete"
            task_state["status"] = "running"
            save_round_state(run_dir, current_round_state)
            save_task_state(run_dir, task_state)
            write_result_views(run_dir, task_state)
            print(
                f"完成第 {round_number}/{rounds} 轮，"
                f"辅助评分 {float(evaluation['score']):.1f}/10",
                flush=True,
            )

            if (
                effective_pause_on_review_signals
                and round_number < rounds
                and _has_review_signals(evaluation)
            ):
                task_state["status"] = "review_required"
                task_state["current_stage"] = "review"
                task_state["completion_reason"] = "review_required"
                save_task_state(run_dir, task_state)
                write_result_views(run_dir, task_state)
                _notify_progress(
                    on_progress,
                    round_number=round_number,
                    rounds=rounds,
                    stage="review_required",
                )
                return task_state

            if (
                previous_prompt is not None
                and previous_evaluation is not None
                and not previous_evaluation["next_round_focus"]
                and not evaluation["next_round_focus"]
                and candidate_prompt == previous_prompt
            ):
                converged = True
                task_state["completion_reason"] = "converged"
                break

        task_state["status"] = "completed"
        task_state["current_stage"] = "complete"
        task_state["last_error"] = None
        if not converged:
            task_state["completion_reason"] = "round_limit"
        save_task_state(run_dir, task_state)
        write_result_views(run_dir, task_state)
        return task_state
    except KeyboardInterrupt:
        task_state["status"] = "interrupted"
        task_state["last_error"] = "用户中断"
        if current_round_state is not None:
            current_round_state["status"] = "interrupted"
            current_round_state["last_error"] = "用户中断"
            save_round_state(run_dir, current_round_state)
        save_task_state(run_dir, task_state)
        _write_failure_views(run_dir, task_state)
        raise
    except Exception as exc:
        task_state["status"] = "failed"
        task_state["last_error"] = str(exc)
        if current_round_state is not None:
            current_round_state["status"] = "failed"
            current_round_state["last_error"] = str(exc)
            save_round_state(run_dir, current_round_state)
        save_task_state(run_dir, task_state)
        _write_failure_views(run_dir, task_state)
        raise


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="执行独立的提示词迭代工作流。")
    parser.add_argument("--run-dir", type=Path, required=True, help="任务结果包目录")
    parser.add_argument(
        "--rounds",
        type=int,
        default=None,
        help="迭代轮数，范围 1 到 10；新任务默认 5 轮，恢复任务默认沿用原计划",
    )
    parser.add_argument("--resume", action="store_true", help="从状态文件恢复任务")
    parser.add_argument(
        "--pause-on-review-signals",
        action="store_true",
        default=None,
        help="评估出现明确待确认边界、风险或过拟合信号时暂停等待业务复核",
    )
    return parser


def main() -> int:
    args = build_argument_parser().parse_args()

    def print_progress(event: dict[str, object]) -> None:
        stage = event["stage"]
        round_label = f"第 {event['round']}/{event['rounds']} 轮"
        if stage == "test":
            print(
                f"{round_label} 测试进度：{event.get('completed', 0)}/{event.get('total', 0)}",
                flush=True,
            )
        elif stage == "review_required":
            print(f"{round_label} 已暂停，等待业务复核", flush=True)
        elif stage == "evaluation_complete":
            print(f"{round_label} 评估完成", flush=True)
        else:
            labels = {
                "generate": "生成候选提示词",
                "evaluate": "开始评估",
            }
            if stage in labels:
                print(f"{round_label} {labels[stage]}", flush=True)

    try:
        config = load_runtime_config()
        client = OpenAICompatibleClient(
            base_url=config.base_url,
            model=config.model,
            api_key=config.api_key,
            timeout=config.timeout,
            thinking_mode=config.thinking_mode,
            max_retries=config.max_retries,
            opener=build_http_opener(config.proxy_mode).open,
        )
        task_state = execute_workflow(
            run_dir=args.run_dir,
            base_url=config.base_url,
            model=config.model,
            rounds=args.rounds,
            client=client,
            resume=args.resume,
            test_concurrency=config.test_concurrency,
            pause_on_review_signals=args.pause_on_review_signals,
            on_progress=print_progress,
        )
    except Exception as exc:
        print(f"执行失败：{exc}", file=sys.stderr)
        return 1
    if task_state["status"] == "review_required":
        print(
            f"已暂停：完成 {task_state['completed_rounds']} 轮，"
            f"请复核 {args.run_dir.resolve()}\\report.md 后使用 --resume 继续。",
            flush=True,
        )
    else:
        print(
            f"执行完成：{task_state['completed_rounds']} 轮，"
            f"结果包位于 {args.run_dir.resolve()}",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
