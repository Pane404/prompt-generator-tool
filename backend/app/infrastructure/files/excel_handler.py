from __future__ import annotations

import logging
from io import BytesIO
from typing import Dict, List

import pandas as pd

from app.core.config import settings
from app.core.logger import get_logger, log_event

logger = get_logger()


def process_excel_file(file) -> List[Dict[str, str]]:
    """读取上传的 Excel 测试集，并返回标准化后的测试数据。"""

    test_data: List[Dict[str, str]] = []

    try:
        filename = getattr(file, "filename", "") or ""
        if not filename.lower().endswith((".xlsx", ".xls")):
            raise ValueError("仅支持 .xlsx 或 .xls 格式的 Excel 文件")

        content = file.file.read()
        if not content:
            raise ValueError("上传的文件为空")

        try:
            dataframe = pd.read_excel(BytesIO(content))
        except Exception as exc:  # pragma: no cover
            raise ValueError(f"无法读取 Excel 文件: {exc}") from exc

        if dataframe.empty:
            raise ValueError("Excel 文件为空或没有数据")

        max_size = settings.MAX_TEST_SET_SIZE
        selected_rows = dataframe.head(max_size)
        log_event(
            logger,
            logging.INFO,
            "开始解析 Excel 测试集",
            event="excel_processing_started",
            row_count=len(dataframe),
            selected_count=len(selected_rows),
        )

        columns = dataframe.columns.tolist()
        for index, row in selected_rows.iterrows():
            user_input = None
            expected_output = None

            if "用户输入" in columns and "期望输出" in columns:
                user_input = str(row["用户输入"]) if pd.notna(row["用户输入"]) else ""
                expected_output = str(row["期望输出"]) if pd.notna(row["期望输出"]) else ""
            elif "user_input" in columns and "expected_output" in columns:
                user_input = str(row["user_input"]) if pd.notna(row["user_input"]) else ""
                expected_output = str(row["expected_output"]) if pd.notna(row["expected_output"]) else ""
            elif len(columns) >= 2:
                user_input = str(row.iloc[0]) if pd.notna(row.iloc[0]) else ""
                expected_output = str(row.iloc[1]) if pd.notna(row.iloc[1]) else ""
            else:
                raise ValueError(f"Excel 文件列数不足，至少需要 2 列，当前只有 {len(columns)} 列")

            if not user_input.strip():
                log_event(
                    logger,
                    logging.WARNING,
                    "检测到空用户输入，已跳过该行",
                    event="excel_row_skipped",
                    row_number=index + 1,
                )
                continue

            test_data.append(
                {
                    "user_input": user_input.strip(),
                    "expected_output": expected_output.strip(),
                }
            )

        if not test_data:
            raise ValueError("Excel 文件中没有有效的测试数据")

        log_event(
            logger,
            logging.INFO,
            "Excel 测试集解析完成",
            event="excel_processing_completed",
            valid_count=len(test_data),
        )
        return test_data
    except ValueError:
        raise
    except Exception as exc:  # pragma: no cover
        log_event(
            logger,
            logging.ERROR,
            "处理 Excel 文件时发生异常",
            event="excel_processing_failed",
            error_type=type(exc).__name__,
        )
        raise ValueError(f"处理 Excel 文件失败: {exc}") from exc
