from pathlib import Path

import pytest

from app.features.prompt_generator.template_store import PromptTemplateStore, TemplateValidationError

BASE_DIR = Path(__file__).parent / "fixtures" / "template_store"
VALID_DIR = BASE_DIR / "valid"
MISMATCH_DIR = BASE_DIR / "mismatch"


def test_template_store_renders_messages():
    store = PromptTemplateStore(str(VALID_DIR))

    messages = store.render_messages(
        "initial_prompt",
        {
            "business_knowledge": "规则",
            "user_input": "输入",
            "expected_output": "输出",
            "uploaded_test_cases_section": "",
        },
    )

    assert len(messages) == 1
    assert messages[0]["role"] == "user"
    assert "规则" in messages[0]["content"]
    assert "输入" in messages[0]["content"]
    assert "输出" in messages[0]["content"]


def test_template_store_rejects_placeholder_mismatch():
    with pytest.raises(TemplateValidationError, match="占位符声明与实际使用不一致"):
        PromptTemplateStore(str(MISMATCH_DIR))


def test_template_store_rejects_missing_context():
    store = PromptTemplateStore(str(VALID_DIR))

    with pytest.raises(TemplateValidationError, match="缺少上下文变量"):
        store.render_messages(
            "optimization",
            {
                "business_knowledge": "规则",
                "reference_examples_text": "样例",
                "current_prompt": "提示词",
                "test_results_text": "结果",
                "evaluation_score": "8.0",
            },
        )
