from io import BytesIO
from types import SimpleNamespace

import pandas as pd
import pytest

from app.core.config import settings
from app.infrastructure.files.excel_handler import process_excel_file


def make_upload(filename: str, rows: list[dict[str, str]]):
    buffer = BytesIO()
    pd.DataFrame(rows).to_excel(buffer, index=False)
    buffer.seek(0)
    return SimpleNamespace(filename=filename, file=buffer)


def test_process_excel_file_reads_supported_columns(monkeypatch):
    monkeypatch.setattr(settings, "MAX_TEST_SET_SIZE", 10)
    upload = make_upload(
        "cases.xlsx",
        [
            {"user_input": "输入 1", "expected_output": "输出 1"},
            {"user_input": "输入 2", "expected_output": "输出 2"},
        ],
    )

    result = process_excel_file(upload)

    assert result == [
        {"user_input": "输入 1", "expected_output": "输出 1"},
        {"user_input": "输入 2", "expected_output": "输出 2"},
    ]


def test_process_excel_file_limits_row_count(monkeypatch):
    monkeypatch.setattr(settings, "MAX_TEST_SET_SIZE", 2)
    upload = make_upload(
        "cases.xlsx",
        [
            {"user_input": "输入 1", "expected_output": "输出 1"},
            {"user_input": "输入 2", "expected_output": "输出 2"},
            {"user_input": "输入 3", "expected_output": "输出 3"},
        ],
    )

    result = process_excel_file(upload)

    assert len(result) == 2
    assert result[-1]["user_input"] == "输入 2"


def test_process_excel_file_rejects_invalid_extension():
    upload = SimpleNamespace(filename="cases.txt", file=BytesIO(b"abc"))

    with pytest.raises(ValueError, match="仅支持"):
        process_excel_file(upload)
