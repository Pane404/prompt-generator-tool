from __future__ import annotations

import logging
from typing import Any, AsyncIterator, Awaitable, Callable, Dict, List

from app.core.config import settings
from app.core.logger import get_logger, log_event
from app.features.prompt_generator.models import (
    EvaluationResult,
    PromptJobInput,
    PromptResponse,
    RoundResult,
    TestItem,
    TestResult,
)
from app.features.prompt_generator.template_store import PromptTemplateStore
from app.features.prompt_generator.validator import PromptValidationError, validate_prompt_structure
from app.infrastructure.ai.llm_client import LLMClient

logger = get_logger()


class PromptWorkflowService:
    """提示词生成、测试、评估与优化的工作流服务。"""

    def __init__(self, template_store: PromptTemplateStore, llm_client: LLMClient):
        self.template_store = template_store
        self.llm_client = llm_client

    async def generate(
        self,
        job_input: PromptJobInput,
        *,
        session_id: str | None = None,
    ) -> PromptResponse:
        reference_examples_text = self._build_reference_examples_text(job_input)
        log_event(
            logger,
            logging.INFO,
            "开始执行同步提示词工作流",
            event="workflow_started",
            session_id=session_id or "sync",
            stage="prompt",
            test_count=len(job_input.test_set),
        )
        initial_prompt = await self._build_valid_prompt(
            template_name="initial_prompt",
            context={
                "business_knowledge": job_input.business_knowledge,
                "user_input": job_input.user_input,
                "expected_output": job_input.expected_output,
                "uploaded_test_cases_section": self._build_uploaded_test_cases_section(job_input),
            },
        )

        rounds: List[RoundResult] = []
        current_prompt = initial_prompt
        current_source = "initial_prompt"
        current_label = "初版提示词"

        for round_number in range(1, settings.MAX_ITERATIONS + 1):
            log_event(
                logger,
                logging.INFO,
                "开始执行新一轮提示词验证",
                event="round_started",
                session_id=session_id or "sync",
                round=round_number,
                stage="test",
                prompt_source=current_source,
                test_count=len(job_input.test_set),
            )
            round_result = await self._run_round(
                round_number=round_number,
                prompt_source=current_source,
                prompt_label=current_label,
                current_prompt=current_prompt,
                job_input=job_input,
                reference_examples_text=reference_examples_text,
            )
            rounds.append(round_result)
            self._log_round_evaluation(round_result, session_id=session_id)

            if self._should_stop(round_result, round_number):
                log_event(
                    logger,
                    logging.INFO,
                    "同步提示词工作流结束",
                    event="workflow_completed",
                    session_id=session_id or "sync",
                    round=round_number,
                    stage="final",
                    score=round_result.evaluation.score,
                    total_rounds=len(rounds),
                )
                return PromptResponse(
                    initial_prompt=initial_prompt,
                    final_prompt=current_prompt,
                    final_score=round(round_result.evaluation.score, 2),
                    total_rounds=len(rounds),
                    rounds=rounds,
                )

            current_prompt = await self._optimize_prompt(
                current_prompt=current_prompt,
                job_input=job_input,
                reference_examples_text=reference_examples_text,
                round_result=round_result,
            )
            current_source = "optimized_prompt"
            current_label = "优化后提示词"
            log_event(
                logger,
                logging.INFO,
                "已生成下一轮优化后提示词",
                event="prompt_ready",
                session_id=session_id or "sync",
                round=round_number + 1,
                stage="prompt",
                prompt_source=current_source,
            )

        raise RuntimeError("工作流未能在预期轮次内完成")

    async def stream(
        self,
        job_input: PromptJobInput,
        disconnect_checker: Callable[[], Awaitable[bool]],
        *,
        session_id: str | None = None,
    ) -> AsyncIterator[Dict[str, Any]]:
        rounds: List[RoundResult] = []
        reference_examples_text = self._build_reference_examples_text(job_input)

        log_event(
            logger,
            logging.INFO,
            "开始执行流式提示词工作流",
            event="workflow_started",
            session_id=session_id,
            stage="prompt",
            test_count=len(job_input.test_set),
        )
        yield self._status_event(
            "正在整理业务规则并生成第 1 轮提示词。",
            round_number=1,
            stage="prompt",
        )
        if await disconnect_checker():
            log_event(
                logger,
                logging.INFO,
                "任务已取消或客户端已断开，停止生成首轮提示词",
                event="workflow_stopped",
                session_id=session_id,
                round=1,
                stage="prompt",
            )
            return

        initial_prompt = await self._build_valid_prompt(
            template_name="initial_prompt",
            context={
                "business_knowledge": job_input.business_knowledge,
                "user_input": job_input.user_input,
                "expected_output": job_input.expected_output,
                "uploaded_test_cases_section": self._build_uploaded_test_cases_section(job_input),
            },
        )
        if await disconnect_checker():
            log_event(
                logger,
                logging.INFO,
                "任务已取消或客户端已断开，停止输出首轮提示词",
                event="workflow_stopped",
                session_id=session_id,
                round=1,
                stage="prompt",
            )
            return

        current_round = 1
        current_prompt = initial_prompt
        current_source = "initial_prompt"
        current_label = "初版提示词"

        yield self._round_prompt_event(
            round_number=current_round,
            prompt_source=current_source,
            prompt_label=current_label,
            prompt_content=current_prompt,
        )
        log_event(
            logger,
            logging.INFO,
            "本轮提示词已准备完成",
            event="prompt_ready",
            session_id=session_id,
            round=current_round,
            stage="prompt",
            prompt_source=current_source,
        )

        while current_round <= settings.MAX_ITERATIONS:
            if await disconnect_checker():
                log_event(
                    logger,
                    logging.INFO,
                    "任务已取消或客户端已断开，停止流式任务",
                    event="workflow_stopped",
                    session_id=session_id,
                    round=current_round,
                    stage="stream",
                )
                return

            yield self._status_event(
                f"第 {current_round} 轮提示词已就绪，正在逐条验证效果。",
                round_number=current_round,
                stage="test",
            )
            log_event(
                logger,
                logging.INFO,
                "开始逐条测试当前轮提示词",
                event="test_started",
                session_id=session_id,
                round=current_round,
                stage="test",
                test_count=len(job_input.test_set),
            )
            test_results: List[TestResult] = []
            total_tests = len(job_input.test_set)
            for index, test_item in enumerate(job_input.test_set, start=1):
                if await disconnect_checker():
                    log_event(
                        logger,
                        logging.INFO,
                        "任务已取消或客户端已断开，停止测试阶段",
                        event="workflow_stopped",
                        session_id=session_id,
                        round=current_round,
                        stage="test",
                        test_index=index,
                    )
                    return

                result = await self._run_single_test(
                    current_prompt=current_prompt,
                    test_item=test_item,
                )
                test_results.append(result)
                log_event(
                    logger,
                    logging.INFO,
                    "已完成单条测试",
                    event="test_item_completed",
                    session_id=session_id,
                    round=current_round,
                    stage="test",
                    test_index=index,
                    test_total=total_tests,
                )
                yield {
                    "type": "test_result",
                    "round": current_round,
                    "index": index,
                    "total": total_tests,
                    **result.model_dump(mode="json"),
                }

            yield self._status_event(
                f"第 {current_round} 轮测试已汇总，正在生成评分和优化建议。",
                round_number=current_round,
                stage="evaluation",
            )
            if await disconnect_checker():
                log_event(
                    logger,
                    logging.INFO,
                    "任务已取消或客户端已断开，停止评估阶段",
                    event="workflow_stopped",
                    session_id=session_id,
                    round=current_round,
                    stage="evaluation",
                )
                return

            evaluation = await self._evaluate_prompt(
                current_prompt=current_prompt,
                job_input=job_input,
                reference_examples_text=reference_examples_text,
                test_results=test_results,
            )
            if await disconnect_checker():
                log_event(
                    logger,
                    logging.INFO,
                    "任务已取消或客户端已断开，停止进入下一轮",
                    event="workflow_stopped",
                    session_id=session_id,
                    round=current_round,
                    stage="evaluation",
                )
                return

            round_result = RoundResult(
                round=current_round,
                prompt_source=current_source,
                prompt_label=current_label,
                prompt_content=current_prompt,
                test_results=test_results,
                evaluation=evaluation,
            )
            rounds.append(round_result)
            self._log_round_evaluation(round_result, session_id=session_id)

            yield self._evaluation_event(current_round, evaluation)
            yield self._round_complete_event(round_result)

            if self._should_stop(round_result, current_round):
                log_event(
                    logger,
                    logging.INFO,
                    "流式提示词工作流结束",
                    event="workflow_completed",
                    session_id=session_id,
                    round=current_round,
                    stage="final",
                    score=round_result.evaluation.score,
                    total_rounds=len(rounds),
                )
                yield {
                    "type": "final_result",
                    "final_prompt": current_prompt,
                    "final_score": round(round_result.evaluation.score, 2),
                    "total_rounds": len(rounds),
                    "rounds": [item.model_dump(mode="json") for item in rounds],
                }
                return

            current_prompt = await self._optimize_prompt(
                current_prompt=current_prompt,
                job_input=job_input,
                reference_examples_text=reference_examples_text,
                round_result=round_result,
            )
            if await disconnect_checker():
                log_event(
                    logger,
                    logging.INFO,
                    "任务已取消或客户端已断开，停止输出优化后提示词",
                    event="workflow_stopped",
                    session_id=session_id,
                    round=current_round + 1,
                    stage="prompt",
                )
                return

            current_round += 1
            current_source = "optimized_prompt"
            current_label = "优化后提示词"

            yield self._status_event(
                f"正在生成第 {current_round} 轮优化后提示词，准备进入下一轮验证。",
                round_number=current_round,
                stage="prompt",
            )
            yield self._round_prompt_event(
                round_number=current_round,
                prompt_source=current_source,
                prompt_label=current_label,
                prompt_content=current_prompt,
            )
            log_event(
                logger,
                logging.INFO,
                "已生成下一轮优化后提示词",
                event="prompt_ready",
                session_id=session_id,
                round=current_round,
                stage="prompt",
                prompt_source=current_source,
            )

    async def _run_round(
        self,
        round_number: int,
        prompt_source: str,
        prompt_label: str,
        current_prompt: str,
        job_input: PromptJobInput,
        reference_examples_text: str,
    ) -> RoundResult:
        test_results = await self._run_tests(
            round_number=round_number,
            current_prompt=current_prompt,
            test_set=job_input.test_set,
        )
        evaluation = await self._evaluate_prompt(
            current_prompt=current_prompt,
            job_input=job_input,
            reference_examples_text=reference_examples_text,
            test_results=test_results,
        )

        return RoundResult(
            round=round_number,
            prompt_source=prompt_source,
            prompt_label=prompt_label,
            prompt_content=current_prompt,
            test_results=test_results,
            evaluation=evaluation,
        )

    async def _run_tests(
        self,
        round_number: int,
        current_prompt: str,
        test_set: List[TestItem],
        disconnect_checker: Callable[[], Awaitable[bool]] | None = None,
    ) -> List[TestResult]:
        results: List[TestResult] = []
        for index, item in enumerate(test_set, start=1):
            if disconnect_checker and await disconnect_checker():
                raise RuntimeError("客户端已断开，测试阶段终止")

            result = await self._run_single_test(
                current_prompt=current_prompt,
                test_item=item,
            )
            results.append(result)
            log_event(
                logger,
                logging.INFO,
                "同步模式完成单条测试",
                event="test_item_completed",
                session_id="sync",
                round=round_number,
                stage="test",
                test_index=index,
                test_total=len(test_set),
            )

        return results

    async def _run_single_test(
        self,
        current_prompt: str,
        test_item: TestItem,
    ) -> TestResult:
        generated_output = await self.llm_client.test_prompt_single(
            prompt=current_prompt,
            user_input=test_item.user_input,
        )
        return TestResult(
            user_input=test_item.user_input,
            expected_output=test_item.expected_output,
            generated_output=generated_output,
        )

    async def _evaluate_prompt(
        self,
        current_prompt: str,
        job_input: PromptJobInput,
        reference_examples_text: str,
        test_results: List[TestResult],
    ) -> EvaluationResult:
        messages = self.template_store.render_messages(
            "evaluation",
            {
                "business_knowledge": job_input.business_knowledge,
                "reference_examples_text": reference_examples_text,
                "current_prompt": current_prompt,
                "test_results_text": self._build_test_results_text(test_results),
            },
        )
        evaluation = await self.llm_client.evaluate_json(messages)
        return EvaluationResult.model_validate(evaluation)

    async def _optimize_prompt(
        self,
        current_prompt: str,
        job_input: PromptJobInput,
        reference_examples_text: str,
        round_result: RoundResult,
    ) -> str:
        return await self._build_valid_prompt(
            template_name="optimization",
            context={
                "business_knowledge": job_input.business_knowledge,
                "reference_examples_text": reference_examples_text,
                "current_prompt": current_prompt,
                "test_results_text": self._build_test_results_text(round_result.test_results),
                "evaluation_score": f"{round_result.evaluation.score:.1f}",
                "evaluation_suggestions_text": self._build_suggestions_text(
                    round_result.evaluation.suggestions
                ),
            },
        )

    async def _build_valid_prompt(
        self,
        template_name: str,
        context: Dict[str, Any],
    ) -> str:
        messages = self.template_store.render_messages(template_name, context)
        retries = max(settings.PROMPT_VALIDATION_RETRIES, 0)

        for attempt in range(retries + 1):
            prompt_content = await self.llm_client.complete_text(
                messages,
                temperature=0.45,
                max_tokens=2200,
            )
            issues = validate_prompt_structure(prompt_content)
            if not issues:
                return prompt_content

            if attempt >= retries:
                raise PromptValidationError(
                    f"{template_name} 输出不符合结构要求：{'；'.join(issues)}"
                )

            messages = [
                *messages,
                {
                    "role": "user",
                    "content": (
                        "你上一次输出不符合结构要求，请只重新输出合格的提示词。"
                        f" 当前问题：{'；'.join(issues)}。"
                    ),
                },
            ]

        raise PromptValidationError(f"{template_name} 未能生成合法提示词")

    def _build_reference_examples_text(self, job_input: PromptJobInput) -> str:
        return "\n".join(
            [
            "### 核心示例",
            f"- 示例输入：\n{job_input.user_input}",
            f"- 期望输出：\n{job_input.expected_output}",
            ]
        )

    def _build_uploaded_test_cases_section(self, job_input: PromptJobInput) -> str:
        if not job_input.has_uploaded_test_set:
            return ""

        blocks = [
            "## Excel 补充样例",
            "以下是用户上传的全部 Excel 数据对，请直接吸收这些样例中的边界条件、字段差异和输出规律，但不要把具体输入写死进最终提示词。",
        ]
        for index, item in enumerate(job_input.test_set, start=1):
            blocks.append(
                "\n".join(
                    [
                        f"样例 {index}",
                        f"- 输入：{item.user_input}",
                        f"- 期望输出：{item.expected_output}",
                    ]
                )
            )

        return "\n\n".join(blocks)

    def _build_test_results_text(self, test_results: List[TestResult]) -> str:
        blocks = []
        for index, item in enumerate(test_results, start=1):
            blocks.append(
                "\n".join(
                    [
                        f"测试 {index}",
                        f"- 输入：{item.user_input}",
                        f"- 期望输出：{item.expected_output}",
                        f"- 模型输出：{item.generated_output}",
                    ]
                )
            )
        return "\n\n".join(blocks)

    def _build_suggestions_text(self, suggestions: List[str]) -> str:
        if not suggestions:
            return "- 暂无明确缺陷，但请继续提升边界条件覆盖和输出稳定性。"
        return "\n".join(f"- {item}" for item in suggestions)

    def _should_stop(self, round_result: RoundResult, round_number: int) -> bool:
        return (
            round_result.evaluation.score >= settings.SCORE_THRESHOLD
            or round_number >= settings.MAX_ITERATIONS
        )

    def _status_event(
        self,
        message: str,
        round_number: int | None = None,
        stage: str | None = None,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"type": "status", "message": message}
        if round_number is not None:
            payload["round"] = round_number
        if stage is not None:
            payload["stage"] = stage
        return payload

    def _round_prompt_event(
        self,
        round_number: int,
        prompt_source: str,
        prompt_label: str,
        prompt_content: str,
    ) -> Dict[str, Any]:
        return {
            "type": "round_prompt",
            "round": round_number,
            "prompt_source": prompt_source,
            "prompt_label": prompt_label,
            "prompt_content": prompt_content,
        }

    def _evaluation_event(
        self,
        round_number: int,
        evaluation: EvaluationResult,
    ) -> Dict[str, Any]:
        return {
            "type": "evaluation",
            "round": round_number,
            "evaluation": evaluation.model_dump(mode="json"),
        }

    def _round_complete_event(self, round_result: RoundResult) -> Dict[str, Any]:
        return {
            "type": "round_complete",
            **round_result.model_dump(mode="json"),
        }

    def _log_round_evaluation(self, round_result: RoundResult, *, session_id: str | None) -> None:
        log_event(
            logger,
            logging.INFO,
            "本轮评估完成",
            event="round_evaluated",
            session_id=session_id or "sync",
            round=round_result.round,
            stage="evaluation",
            score=round_result.evaluation.score,
            suggestion_count=len(round_result.evaluation.suggestions),
        )
