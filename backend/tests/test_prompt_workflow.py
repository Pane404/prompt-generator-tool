import asyncio

import pytest

from app.core.config import settings
from app.features.prompt_generator.models import PromptJobInput, TestItem as PromptTestItem
from app.features.prompt_generator.template_store import PromptTemplateStore
from app.features.prompt_generator.workflow import PromptWorkflowService


VALID_PROMPT_V1 = """## 角色
你是助手
## 任务目标
完成任务
## 数据源
{data_source}
## 任务要求
根据规则输出结果
## 输出格式
文本
"""

VALID_PROMPT_V2 = """## 角色
你是优化助手
## 任务目标
更稳定地完成任务
## 数据源
{data_source}
## 任务要求
补强边界条件并稳定输出
## 输出格式
文本
"""

INVALID_PROMPT = "## 角色\n只有角色\n"


class FakeLLMClient:
    def __init__(self, prompts, evaluations, generated_outputs):
        self.prompts = list(prompts)
        self.evaluations = list(evaluations)
        self.generated_outputs = list(generated_outputs)
        self.complete_text_calls = 0
        self.complete_text_messages = []
        self.test_calls = []
        self.evaluation_messages = []

    async def complete_text(self, messages, temperature=0.4, max_tokens=2200):
        self.complete_text_calls += 1
        self.complete_text_messages.append(messages)
        return self.prompts.pop(0)

    async def test_prompt_single(self, prompt, user_input):
        self.test_calls.append((prompt, user_input))
        return self.generated_outputs.pop(0)

    async def evaluate_json(self, messages):
        self.evaluation_messages.append(messages)
        return self.evaluations.pop(0)


@pytest.fixture
def template_store():
    return PromptTemplateStore()


@pytest.fixture
def job_input():
    return PromptJobInput(
        business_knowledge="规则 A：输出需稳定。",
        user_input="核心输入",
        expected_output="核心输出",
        test_set=[
            PromptTestItem(user_input="测试输入 1", expected_output="测试输出 1"),
        ],
    )


def test_generate_uses_round_oriented_semantics(template_store, job_input, monkeypatch):
    async def run_test():
        monkeypatch.setattr(settings, "MAX_ITERATIONS", 3)
        monkeypatch.setattr(settings, "SCORE_THRESHOLD", 9.0)

        fake_client = FakeLLMClient(
            prompts=[VALID_PROMPT_V1, VALID_PROMPT_V2],
            evaluations=[
                {"score": 8.2, "suggestions": ["补充边界条件"]},
                {"score": 9.1, "suggestions": ["继续保持输出稳定性"]},
            ],
            generated_outputs=["结果 1", "结果 2"],
        )
        service = PromptWorkflowService(template_store, fake_client)

        response = await service.generate(job_input)

        assert response.total_rounds == 2
        assert response.rounds[0].round == 1
        assert response.rounds[0].prompt_source == "initial_prompt"
        assert response.rounds[0].prompt_content == VALID_PROMPT_V1
        assert response.rounds[1].round == 2
        assert response.rounds[1].prompt_source == "optimized_prompt"
        assert response.rounds[1].prompt_content == VALID_PROMPT_V2
        assert response.final_prompt == VALID_PROMPT_V2
        assert response.final_score == pytest.approx(9.1)
        assert fake_client.test_calls[0][0] == VALID_PROMPT_V1
        assert fake_client.test_calls[1][0] == VALID_PROMPT_V2

    asyncio.run(run_test())


def test_generate_retries_when_prompt_structure_invalid(template_store, job_input, monkeypatch):
    async def run_test():
        monkeypatch.setattr(settings, "MAX_ITERATIONS", 1)
        monkeypatch.setattr(settings, "PROMPT_VALIDATION_RETRIES", 1)
        monkeypatch.setattr(settings, "SCORE_THRESHOLD", 9.0)

        fake_client = FakeLLMClient(
            prompts=[INVALID_PROMPT, VALID_PROMPT_V1],
            evaluations=[{"score": 9.5, "suggestions": ["很好"]}],
            generated_outputs=["结果 1"],
        )
        service = PromptWorkflowService(template_store, fake_client)

        response = await service.generate(job_input)

        assert response.initial_prompt == VALID_PROMPT_V1
        assert fake_client.complete_text_calls == 2

    asyncio.run(run_test())


def test_stream_emits_prompt_then_test_then_evaluation(template_store, job_input, monkeypatch):
    async def run_test():
        monkeypatch.setattr(settings, "MAX_ITERATIONS", 2)
        monkeypatch.setattr(settings, "SCORE_THRESHOLD", 9.0)

        fake_client = FakeLLMClient(
            prompts=[VALID_PROMPT_V1],
            evaluations=[{"score": 9.4, "suggestions": ["收敛完成"]}],
            generated_outputs=["结果 1"],
        )
        service = PromptWorkflowService(template_store, fake_client)

        async def never_disconnect():
            return False

        events = []
        async for event in service.stream(job_input, disconnect_checker=never_disconnect):
            events.append(event)

        event_types = [event["type"] for event in events]
        assert event_types == [
            "status",
            "round_prompt",
            "status",
            "test_result",
            "status",
            "evaluation",
            "round_complete",
            "final_result",
        ]
        assert events[1]["prompt_source"] == "initial_prompt"
        assert events[-1]["final_prompt"] == VALID_PROMPT_V1

    asyncio.run(run_test())


def test_stream_pushes_each_batch_test_result_and_evaluation_uses_merged_results(
    template_store,
    monkeypatch,
):
    async def run_test():
        monkeypatch.setattr(settings, "MAX_ITERATIONS", 1)
        monkeypatch.setattr(settings, "SCORE_THRESHOLD", 9.0)

        job_input = PromptJobInput(
            business_knowledge="规则 B：逐条测试并汇总评估。",
            user_input="核心输入",
            expected_output="核心输出",
            test_set=[
                PromptTestItem(user_input="测试输入 1", expected_output="测试输出 1"),
                PromptTestItem(user_input="测试输入 2", expected_output="测试输出 2"),
            ],
        )

        fake_client = FakeLLMClient(
            prompts=[VALID_PROMPT_V1],
            evaluations=[{"score": 8.8, "suggestions": ["补充第二条边界条件"]}],
            generated_outputs=["结果 1", "结果 2"],
        )
        service = PromptWorkflowService(template_store, fake_client)

        async def never_disconnect():
            return False

        events = []
        async for event in service.stream(job_input, disconnect_checker=never_disconnect):
            events.append(event)

        event_types = [event["type"] for event in events]
        assert event_types == [
            "status",
            "round_prompt",
            "status",
            "test_result",
            "test_result",
            "status",
            "evaluation",
            "round_complete",
            "final_result",
        ]
        assert events[3]["index"] == 1
        assert events[3]["generated_output"] == "结果 1"
        assert events[4]["index"] == 2
        assert events[4]["generated_output"] == "结果 2"
        assert fake_client.test_calls == [
            (VALID_PROMPT_V1, "测试输入 1"),
            (VALID_PROMPT_V1, "测试输入 2"),
        ]

        evaluation_user_message = fake_client.evaluation_messages[0][0]["content"]
        assert "## 核心案例" in evaluation_user_message
        assert "测试 1" in evaluation_user_message
        assert "测试 2" in evaluation_user_message
        assert "结果 1" in evaluation_user_message
        assert "结果 2" in evaluation_user_message
        assert "### 额外测试样例" not in evaluation_user_message
        assert evaluation_user_message.count("测试输入 1") == 1
        assert evaluation_user_message.count("测试输入 2") == 1

    asyncio.run(run_test())


def test_generate_includes_uploaded_excel_examples_in_initial_prompt_context(
    template_store,
    monkeypatch,
):
    async def run_test():
        monkeypatch.setattr(settings, "MAX_ITERATIONS", 1)
        monkeypatch.setattr(settings, "SCORE_THRESHOLD", 9.0)

        job_input = PromptJobInput(
            business_knowledge="规则 C：首轮提示词也要吸收 Excel 中的样例。",
            user_input="核心输入",
            expected_output="核心输出",
            test_set=[
                PromptTestItem(user_input="Excel 输入 1", expected_output="Excel 输出 1"),
                PromptTestItem(user_input="Excel 输入 2", expected_output="Excel 输出 2"),
            ],
            has_uploaded_test_set=True,
        )

        fake_client = FakeLLMClient(
            prompts=[VALID_PROMPT_V1],
            evaluations=[{"score": 9.2, "suggestions": ["保持稳定"]}],
            generated_outputs=["结果 1", "结果 2"],
        )
        service = PromptWorkflowService(template_store, fake_client)

        response = await service.generate(job_input)

        initial_prompt_user_message = fake_client.complete_text_messages[0][0]["content"]
        assert response.initial_prompt == VALID_PROMPT_V1
        assert "## Excel 补充样例" in initial_prompt_user_message
        assert "Excel 输入 1" in initial_prompt_user_message
        assert "Excel 输出 2" in initial_prompt_user_message

    asyncio.run(run_test())


def test_optimization_keeps_only_core_example_in_case_section(
    template_store,
    monkeypatch,
):
    async def run_test():
        monkeypatch.setattr(settings, "MAX_ITERATIONS", 2)
        monkeypatch.setattr(settings, "SCORE_THRESHOLD", 9.0)

        job_input = PromptJobInput(
            business_knowledge="规则 C：优化阶段不要重复铺开 Excel 样例。",
            user_input="核心输入",
            expected_output="核心输出",
            test_set=[
                PromptTestItem(user_input="Excel 输入 1", expected_output="Excel 输出 1"),
                PromptTestItem(user_input="Excel 输入 2", expected_output="Excel 输出 2"),
            ],
            has_uploaded_test_set=True,
        )

        fake_client = FakeLLMClient(
            prompts=[VALID_PROMPT_V1, VALID_PROMPT_V2],
            evaluations=[
                {"score": 8.3, "suggestions": ["补充 Excel 第二条边界条件"]},
                {"score": 9.2, "suggestions": ["保持稳定"]},
            ],
            generated_outputs=["结果 1", "结果 2", "结果 3", "结果 4"],
        )
        service = PromptWorkflowService(template_store, fake_client)

        response = await service.generate(job_input)

        optimization_user_message = fake_client.complete_text_messages[1][0]["content"]
        assert response.final_prompt == VALID_PROMPT_V2
        assert "## 核心案例" in optimization_user_message
        assert "### 核心示例" in optimization_user_message
        assert "核心输入" in optimization_user_message
        assert "核心输出" in optimization_user_message
        assert "### 额外测试样例" not in optimization_user_message
        assert optimization_user_message.count("Excel 输入 1") == 1
        assert optimization_user_message.count("Excel 输入 2") == 1
        assert "测试 1" in optimization_user_message
        assert "测试 2" in optimization_user_message
        assert "结果 1" in optimization_user_message
        assert "结果 2" in optimization_user_message

    asyncio.run(run_test())


def test_stream_stops_when_disconnect_requested_during_test_phase(template_store, monkeypatch):
    async def run_test():
        monkeypatch.setattr(settings, "MAX_ITERATIONS", 1)
        monkeypatch.setattr(settings, "SCORE_THRESHOLD", 9.0)

        job_input = PromptJobInput(
            business_knowledge="规则 D：允许在测试中途取消。",
            user_input="核心输入",
            expected_output="核心输出",
            test_set=[
                PromptTestItem(user_input="测试输入 1", expected_output="测试输出 1"),
                PromptTestItem(user_input="测试输入 2", expected_output="测试输出 2"),
            ],
        )

        fake_client = FakeLLMClient(
            prompts=[VALID_PROMPT_V1],
            evaluations=[{"score": 9.0, "suggestions": ["不会走到这里"]}],
            generated_outputs=["结果 1", "结果 2"],
        )
        service = PromptWorkflowService(template_store, fake_client)

        async def stop_after_first_result():
            return len(fake_client.test_calls) >= 1

        events = []
        async for event in service.stream(job_input, disconnect_checker=stop_after_first_result):
            events.append(event)

        assert [event["type"] for event in events] == [
            "status",
            "round_prompt",
            "status",
            "test_result",
        ]
        assert events[-1]["generated_output"] == "结果 1"
        assert fake_client.evaluation_messages == []

    asyncio.run(run_test())
