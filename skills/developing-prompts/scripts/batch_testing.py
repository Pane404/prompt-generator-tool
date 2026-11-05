from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
from typing import Callable

from task_inputs import TestCase


def render_test_prompt(candidate_prompt: str, test_input: str) -> str:
    return candidate_prompt.replace("{data_source}", test_input)


def prompt_digest(candidate_prompt: str) -> str:
    return sha256(candidate_prompt.strip().encode("utf-8")).hexdigest()


def _new_result(index: int, test_case: TestCase, digest: str) -> dict[str, object]:
    return {
        "index": index,
        "prompt_digest": digest,
        "status": "pending",
        "user_input": test_case.user_input,
        "expected_output": test_case.expected_output,
        "generated_output": "",
        "error": None,
    }


def run_test_batch(
    candidate_prompt: str,
    test_cases: list[TestCase],
    client: object,
    *,
    max_workers: int = 3,
    existing_results: list[dict[str, object]] | None = None,
    on_progress: Callable[[list[dict[str, object]]], None] | None = None,
) -> list[dict[str, object]]:
    worker_count = max(1, min(max_workers, 3, len(test_cases)))
    digest = prompt_digest(candidate_prompt)
    previous = {
        item["index"]: item
        for item in (existing_results or [])
        if isinstance(item, dict)
        and isinstance(item.get("index"), int)
        and not isinstance(item["index"], bool)
    }
    results: dict[int, dict[str, object]] = {}
    pending: list[tuple[int, TestCase]] = []
    for index, test_case in enumerate(test_cases, start=1):
        old = previous.get(index)
        if (
            old
            and old.get("status") == "completed"
            and old.get("user_input") == test_case.user_input
            and old.get("expected_output") == test_case.expected_output
            and old.get("prompt_digest") == digest
            and isinstance(old.get("generated_output"), str)
            and bool(old["generated_output"].strip())
        ):
            results[index] = dict(old)
        else:
            results[index] = _new_result(index, test_case, digest)
            pending.append((index, test_case))

    def snapshot() -> list[dict[str, object]]:
        return [results[index] for index in sorted(results)]

    def execute(test_case: TestCase) -> str:
        output = client.complete(
            render_test_prompt(candidate_prompt, test_case.user_input),
            temperature=0.3,
            max_tokens=2200,
        )
        if not isinstance(output, str) or not output.strip():
            raise ValueError("模型测试输出不能为空")
        return output

    if pending:
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            future_map = {
                executor.submit(execute, test_case): (index, test_case)
                for index, test_case in pending
            }
            for future in as_completed(future_map):
                index, test_case = future_map[future]
                try:
                    generated_output = future.result()
                    results[index] = {
                        "index": index,
                        "prompt_digest": digest,
                        "status": "completed",
                        "user_input": test_case.user_input,
                        "expected_output": test_case.expected_output,
                        "generated_output": generated_output,
                        "error": None,
                    }
                except Exception as exc:
                    results[index] = {
                        "index": index,
                        "prompt_digest": digest,
                        "status": "failed",
                        "user_input": test_case.user_input,
                        "expected_output": test_case.expected_output,
                        "generated_output": "",
                        "error": str(exc),
                    }
                if on_progress:
                    on_progress(snapshot())

    final_results = snapshot()
    failed = [item for item in final_results if item["status"] != "completed"]
    if failed:
        indexes = "、".join(str(item["index"]) for item in failed)
        raise RuntimeError(f"批量测试失败，待重试序号：{indexes}")
    return final_results
