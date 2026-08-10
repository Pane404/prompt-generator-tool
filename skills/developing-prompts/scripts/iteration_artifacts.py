from __future__ import annotations

from difflib import unified_diff
from pathlib import Path

from state_store import atomic_write_json, atomic_write_text, round_artifact_paths


def write_round_change_artifacts(
    run_dir: Path,
    round_number: int,
    candidate_prompt: str,
    *,
    previous_prompt: str | None = None,
    focus: list[str] | None = None,
) -> dict[str, object]:
    paths = round_artifact_paths(run_dir, round_number)
    if previous_prompt is None:
        change_set: dict[str, object] = {
            "schema_version": 1,
            "round": round_number,
            "base_round": None,
            "source": "initial",
            "focus": [],
            "changed": True,
            "added_lines": len(candidate_prompt.splitlines()),
            "removed_lines": 0,
            "diff_file": None,
        }
    else:
        diff_lines = list(
            unified_diff(
                previous_prompt.splitlines(),
                candidate_prompt.splitlines(),
                fromfile=f"round-{round_number - 1:03d}/prompt.md",
                tofile=f"round-{round_number:03d}/prompt.md",
                lineterm="",
            )
        )
        diff_text = "\n".join(diff_lines)
        atomic_write_text(paths["diff"], diff_text)
        change_set = {
            "schema_version": 1,
            "round": round_number,
            "base_round": round_number - 1,
            "source": "optimized" if focus else "stability_confirmation",
            "focus": list(focus or []),
            "changed": previous_prompt != candidate_prompt,
            "added_lines": sum(
                line.startswith("+") and not line.startswith("+++")
                for line in diff_lines
            ),
            "removed_lines": sum(
                line.startswith("-") and not line.startswith("---")
                for line in diff_lines
            ),
            "diff_file": f"rounds/round-{round_number:03d}/prompt.diff",
        }
    atomic_write_json(paths["changes"], change_set)
    return change_set
