from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, Dict
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import StreamingResponse

from app.core.config import settings
from app.core.logger import (
    get_logger,
    log_event,
    normalize_client_id,
    reset_log_client_id,
    set_log_client_id,
)
from app.features.prompt_generator.models import (
    PromptJobInput,
    PromptResponse,
    StreamSessionResponse,
    StreamSessionStatusResponse,
    TestItem,
)
from app.features.prompt_generator.template_store import TemplateValidationError
from app.features.prompt_generator.validator import PromptValidationError
from app.infrastructure.ai.llm_client import ModelResponseError
from app.infrastructure.files.excel_handler import process_excel_file
from app.runtime import prompt_workflow_service, stream_session_store

router = APIRouter()
logger = get_logger()


def _validate_text_length(field_name: str, value: str, max_length: int) -> None:
    if len(value) > max_length:
        raise HTTPException(
            status_code=400,
            detail=f"{field_name} 长度超过限制（{max_length} 字符）",
        )


def _build_job_input(
    business_knowledge: str,
    user_input: str,
    expected_output: str,
    excel_file: UploadFile | None,
) -> PromptJobInput:
    cleaned_business = business_knowledge.strip()
    cleaned_input = user_input.strip()
    cleaned_expected = expected_output.strip()

    _validate_text_length("业务知识 / 规则", cleaned_business, settings.MAX_BUSINESS_KNOWLEDGE_LENGTH)
    _validate_text_length("示例输入", cleaned_input, settings.MAX_INPUT_LENGTH)
    _validate_text_length("期望输出", cleaned_expected, settings.MAX_INPUT_LENGTH)

    if not cleaned_business or not cleaned_input or not cleaned_expected:
        raise HTTPException(status_code=400, detail="业务知识、示例输入和期望输出均不能为空")

    if excel_file:
        parsed_rows = process_excel_file(excel_file)
        test_set = [TestItem.model_validate(row) for row in parsed_rows]
    else:
        test_set = [
            TestItem(
                user_input=cleaned_input,
                expected_output=cleaned_expected,
            )
        ]

    return PromptJobInput(
        business_knowledge=cleaned_business,
        user_input=cleaned_input,
        expected_output=cleaned_expected,
        test_set=test_set,
        has_uploaded_test_set=bool(excel_file),
    )


def _serialize_sse_event(payload: Dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _attach_request_id_to_http_error(exc: HTTPException, request_id: str) -> HTTPException:
    headers = dict(exc.headers or {})
    headers["X-Request-ID"] = request_id
    return HTTPException(status_code=exc.status_code, detail=exc.detail, headers=headers)


def _session_client_id(payload: dict[str, Any] | None, fallback: str | None = None) -> str | None:
    if payload:
        stored_client_id = normalize_client_id(payload.get("client_id"))
        if stored_client_id:
            return stored_client_id
    return normalize_client_id(fallback)


@router.post("/generate-prompt", response_model=PromptResponse)
async def generate_prompt(
    response: Response,
    businessKnowledge: str = Form(..., min_length=1),
    userInput: str = Form(..., min_length=1),
    expectedOutput: str = Form(..., min_length=1),
    excelFile: UploadFile | None = File(None),
    client_id: str | None = Form(None),
):
    request_id = str(uuid4())
    response.headers["X-Request-ID"] = request_id
    log_token = set_log_client_id(client_id)

    try:
        job_input = _build_job_input(
            business_knowledge=businessKnowledge,
            user_input=userInput,
            expected_output=expectedOutput,
            excel_file=excelFile,
        )
        log_event(
            logger,
            logging.INFO,
            "收到同步提示词生成请求",
            event="sync_request_received",
            route="generate-prompt",
            request_id=request_id,
            has_excel=bool(excelFile),
            test_count=len(job_input.test_set),
        )
        prompt_response = await prompt_workflow_service.generate(job_input)
        log_event(
            logger,
            logging.INFO,
            "同步提示词生成完成",
            event="sync_request_completed",
            route="generate-prompt",
            request_id=request_id,
            total_rounds=prompt_response.total_rounds,
            score=prompt_response.final_score,
        )
        return prompt_response.model_copy(update={"request_id": request_id})
    except HTTPException as exc:
        raise _attach_request_id_to_http_error(exc, request_id) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
            headers={"X-Request-ID": request_id},
        ) from exc
    except (TemplateValidationError, PromptValidationError, ModelResponseError) as exc:
        log_event(
            logger,
            logging.ERROR,
            "同步提示词工作流失败",
            event="sync_request_failed",
            route="generate-prompt",
            request_id=request_id,
            error_type=type(exc).__name__,
        )
        raise HTTPException(
            status_code=500,
            detail=str(exc),
            headers={"X-Request-ID": request_id},
        ) from exc
    except Exception as exc:  # pragma: no cover
        log_event(
            logger,
            logging.ERROR,
            "生成提示词失败",
            event="sync_request_failed",
            route="generate-prompt",
            request_id=request_id,
            error_type=type(exc).__name__,
        )
        raise HTTPException(
            status_code=500,
            detail="生成提示词失败，请稍后重试",
            headers={"X-Request-ID": request_id},
        ) from exc
    finally:
        reset_log_client_id(log_token)


@router.post("/generate-prompt-stream", response_model=StreamSessionResponse)
async def create_stream_session(
    businessKnowledge: str = Form(..., min_length=1),
    userInput: str = Form(..., min_length=1),
    expectedOutput: str = Form(..., min_length=1),
    excelFile: UploadFile | None = File(None),
    client_id: str | None = Form(None),
):
    normalized_client_id = normalize_client_id(client_id)
    log_token = set_log_client_id(normalized_client_id)
    try:
        job_input = _build_job_input(
            business_knowledge=businessKnowledge,
            user_input=userInput,
            expected_output=expectedOutput,
            excel_file=excelFile,
        )
        session_id = stream_session_store.create(
            {
                "job_input": job_input.model_dump(mode="json"),
                "client_id": normalized_client_id,
            }
        )
        log_event(
            logger,
            logging.INFO,
            "已创建流式会话",
            event="stream_session_created",
            session_id=session_id,
            route="generate-prompt-stream",
            has_excel=bool(excelFile),
            test_count=len(job_input.test_set),
        )
        return StreamSessionResponse(session_id=session_id)
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # pragma: no cover
        log_event(
            logger,
            logging.ERROR,
            "创建流式会话失败",
            event="stream_session_create_failed",
            route="generate-prompt-stream",
            error_type=type(exc).__name__,
        )
        raise HTTPException(status_code=500, detail="创建流式会话失败，请稍后重试") from exc
    finally:
        reset_log_client_id(log_token)


@router.post("/generate-prompt-stream/cancel")
async def cancel_stream_session(
    session_id: str = Form(..., min_length=1),
    client_id: str | None = Form(None),
):
    payload = stream_session_store.get(session_id)
    log_token = set_log_client_id(_session_client_id(payload, client_id))
    status = stream_session_store.cancel(session_id)
    try:
        if status is None:
            raise HTTPException(status_code=404, detail="Session 不存在或已过期")

        log_event(
            logger,
            logging.INFO,
            "收到流式任务取消请求",
            event="stream_session_cancel_requested",
            session_id=session_id,
            status=status,
        )
        return {"session_id": session_id, "status": status}
    finally:
        reset_log_client_id(log_token)


@router.get("/generate-prompt-stream/status", response_model=StreamSessionStatusResponse)
async def get_stream_session_status(session_id: str, client_id: str | None = None):
    payload = stream_session_store.get(session_id)
    log_token = set_log_client_id(_session_client_id(payload, client_id))
    if payload is None:
        reset_log_client_id(log_token)
        raise HTTPException(status_code=404, detail="Session 不存在或已过期")

    try:
        log_event(
            logger,
            logging.INFO,
            "查询流式会话状态",
            event="stream_session_status_requested",
            session_id=session_id,
            status=payload.get("status", "pending"),
        )
        return StreamSessionStatusResponse(
            session_id=session_id,
            status=str(payload.get("status", "pending")),
            terminal_payload=payload.get("terminal_payload"),
            error_message=payload.get("error_message"),
        )
    finally:
        reset_log_client_id(log_token)


@router.get("/generate-prompt-stream")
async def generate_prompt_stream(request: Request, session_id: str, client_id: str | None = None):
    claimed_status, payload = stream_session_store.claim(session_id)
    if claimed_status is None:
        raise HTTPException(status_code=404, detail="Session 不存在或已过期")
    if payload is None:
        raise HTTPException(
            status_code=409,
            detail=f"Session 当前状态为 {claimed_status}，不能重复消费",
        )

    effective_client_id = _session_client_id(payload, client_id)

    async def event_generator():
        log_token = set_log_client_id(effective_client_id)
        job_input = PromptJobInput.model_validate(payload["job_input"])
        log_event(
            logger,
            logging.INFO,
            "开始输出流式结果",
            event="stream_session_started",
            session_id=session_id,
            test_count=len(job_input.test_set),
        )

        async def should_stop() -> bool:
            return await request.is_disconnected() or stream_session_store.is_canceled(session_id)

        try:
            async for event in prompt_workflow_service.stream(
                job_input,
                disconnect_checker=should_stop,
                session_id=session_id,
            ):
                if event.get("type") == "final_result":
                    stream_session_store.set_status(
                        session_id,
                        "completed",
                        terminal_payload=event,
                        error_message=None,
                        completed_at=time.time(),
                    )
                if await should_stop():
                    log_event(
                        logger,
                        logging.INFO,
                        "任务已取消或客户端已断开，结束 SSE 输出",
                        event="stream_output_stopped",
                        session_id=session_id,
                        status=stream_session_store.get_status(session_id),
                    )
                    return
                yield _serialize_sse_event(event)

            if not stream_session_store.is_canceled(session_id):
                stream_session_store.set_status(
                    session_id,
                    "completed",
                    completed_at=time.time(),
                )
            log_event(
                logger,
                logging.INFO,
                "流式会话完成",
                event="stream_session_completed",
                session_id=session_id,
                status=stream_session_store.get_status(session_id),
            )
        except Exception as exc:
            error_payload = {"type": "error", "message": str(exc)}
            stream_session_store.set_status(
                session_id,
                "failed",
                terminal_payload=error_payload,
                error_message=str(exc),
                failed_at=time.time(),
            )
            log_event(
                logger,
                logging.ERROR,
                "流式生成失败",
                event="stream_session_failed",
                session_id=session_id,
                error_type=type(exc).__name__,
            )
            yield _serialize_sse_event(error_payload)
            await asyncio.sleep(0.05)
        finally:
            log_event(
                logger,
                logging.INFO,
                "流式会话已关闭，终态将保留到 TTL 清理",
                event="stream_session_closed",
                session_id=session_id,
                status=stream_session_store.get_status(session_id),
            )
            reset_log_client_id(log_token)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
