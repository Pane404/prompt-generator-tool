from __future__ import annotations

import hashlib
import warnings
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class TestCase:
    user_input: str
    expected_output: str


@dataclass(frozen=True)
class RunInputs:
    business_rules: str
    core_input: str
    expected_output: str
    test_cases: list[TestCase]
    review_notes: str = ""


def _read_required_text(run_dir: Path, filename: str) -> str:
    path = run_dir / filename
    if not path.is_file():
        raise ValueError(f"缺少必需输入文件：{filename}")
    content = path.read_text(encoding="utf-8").strip()
    if not content:
        raise ValueError(f"输入文件不能为空：{filename}")
    return content


def load_run_inputs(run_dir: Path) -> RunInputs:
    test_cases_path = run_dir / "test-cases.xlsx"
    review_notes_path = run_dir / "review-notes.md"
    return RunInputs(
        business_rules=_read_required_text(run_dir, "business-rules.md"),
        core_input=_read_required_text(run_dir, "core-input.md"),
        expected_output=_read_required_text(run_dir, "expected-output.md"),
        test_cases=load_excel_test_cases(test_cases_path) if test_cases_path.is_file() else [],
        review_notes=(
            review_notes_path.read_text(encoding="utf-8").strip()
            if review_notes_path.is_file()
            else ""
        ),
    )


def load_excel_test_cases(path: Path) -> list[TestCase]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise RuntimeError("读取 test-cases.xlsx 需要安装 openpyxl") from exc

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook.active
        rows = list(sheet.iter_rows(values_only=True))
    finally:
        workbook.close()
    if len(rows) < 2:
        raise ValueError("test-cases.xlsx 必须包含表头和至少一条数据")

    headers = [str(value).strip() if value is not None else "" for value in rows[0]]
    if "user_input" in headers and "expected_output" in headers:
        input_index = headers.index("user_input")
        expected_index = headers.index("expected_output")
    elif len(headers) >= 2:
        input_index, expected_index = 0, 1
    else:
        raise ValueError("test-cases.xlsx 至少需要两列")

    test_cases: list[TestCase] = []
    for row_number, row in enumerate(rows[1:], start=2):
        user_input = str(row[input_index]).strip() if row[input_index] is not None else ""
        expected_output = (
            str(row[expected_index]).strip() if row[expected_index] is not None else ""
        )
        if not user_input and not expected_output:
            continue
        if not user_input or not expected_output:
            raise ValueError(f"test-cases.xlsx 第 {row_number} 行存在空字段")
        test_cases.append(TestCase(user_input=user_input, expected_output=expected_output))

    if not test_cases:
        raise ValueError("test-cases.xlsx 没有可用数据")
    if len(test_cases) > 10:
        raise ValueError("test-cases.xlsx 最多允许 10 条数据")
    return test_cases


def compute_input_digest(run_dir: Path) -> str:
    digest = hashlib.sha256()
    for filename in (
        "business-rules.md",
        "core-input.md",
        "expected-output.md",
        "test-cases.xlsx",
        "review-notes.md",
    ):
        path = run_dir / filename
        digest.update(filename.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes() if path.is_file() else b"<missing>")
        digest.update(b"\0")
    return digest.hexdigest()
