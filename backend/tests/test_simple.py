from app.features.prompt_generator.validator import validate_prompt_structure


def test_validate_prompt_structure_accepts_required_sections():
    prompt = """## 角色
你是助手
## 任务目标
完成任务
## 数据源
{data_source}
## 任务要求
按照规则输出
## 输出格式
JSON
"""

    assert validate_prompt_structure(prompt) == []


def test_validate_prompt_structure_reports_missing_sections():
    prompt = """## 角色
你是助手
## 数据源
真实输入
"""

    issues = validate_prompt_structure(prompt)

    assert any("任务目标" in item for item in issues)
    assert any("任务要求" in item for item in issues)
    assert any("输出格式" in item for item in issues)
    assert any("{data_source}" in item for item in issues)
