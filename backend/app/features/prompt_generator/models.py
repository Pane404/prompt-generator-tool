from typing import List, Literal

from pydantic import BaseModel, Field, field_validator


class TestItem(BaseModel):
    """测试项模型。"""

    user_input: str = Field(..., min_length=1, description="用户输入")
    expected_output: str = Field(..., min_length=1, description="期望输出")

    @field_validator("user_input", "expected_output")
    @classmethod
    def validate_not_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("字段不能为空")
        return cleaned


class PromptJobInput(BaseModel):
    """内部工作流输入模型。"""

    business_knowledge: str = Field(..., min_length=1, description="业务知识 / 规则")
    user_input: str = Field(..., min_length=1, description="核心示例输入")
    expected_output: str = Field(..., min_length=1, description="核心示例期望输出")
    test_set: List[TestItem] = Field(default_factory=list, description="测试集")
    has_uploaded_test_set: bool = Field(default=False, description="是否使用了 Excel 测试集")


class EvaluationResult(BaseModel):
    """评估结果。"""

    score: float = Field(..., ge=0, le=10, description="整体评分")
    suggestions: List[str] = Field(default_factory=list, description="修改建议列表")


class TestResult(BaseModel):
    """模型测试结果。"""

    user_input: str = Field(..., description="用户输入")
    expected_output: str = Field(..., description="期望输出")
    generated_output: str = Field(..., description="生成输出")


class RoundResult(BaseModel):
    """单轮迭代结果。"""

    round: int = Field(..., ge=1, description="轮次")
    prompt_source: Literal["initial_prompt", "optimized_prompt"] = Field(
        ..., description="本轮提示词来源"
    )
    prompt_label: str = Field(..., description="本轮提示词标签")
    prompt_content: str = Field(..., description="本轮参与测试的提示词")
    test_results: List[TestResult] = Field(default_factory=list, description="测试结果")
    evaluation: EvaluationResult = Field(..., description="本轮评估结果")


class PromptResponse(BaseModel):
    """同步接口返回结果。"""

    request_id: str | None = Field(default=None, description="请求追踪标识")
    initial_prompt: str = Field(..., description="第 1 轮提示词")
    final_prompt: str = Field(..., description="最终提示词")
    final_score: float = Field(..., description="最终评分")
    total_rounds: int = Field(..., description="完成的总轮次")
    rounds: List[RoundResult] = Field(default_factory=list, description="所有已完成轮次")


class StreamSessionResponse(BaseModel):
    """流式会话创建响应。"""

    session_id: str = Field(..., description="SSE 会话标识")


class StreamSessionStatusResponse(BaseModel):
    """流式会话状态响应。"""

    session_id: str = Field(..., description="SSE 会话标识")
    status: Literal["pending", "processing", "completed", "canceled", "failed"] = Field(
        ..., description="当前会话状态"
    )
    terminal_payload: dict[str, object] | None = Field(
        default=None,
        description="终态事件载荷，供前端在断流后兜底恢复结果",
    )
    error_message: str | None = Field(default=None, description="失败时的错误信息")
