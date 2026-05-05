import json

import pytest
from fastapi.testclient import TestClient

import main
from app.features.prompt_generator.models import (
    EvaluationResult,
    PromptResponse,
    RoundResult,
    TestResult as PromptTestResult,
)
from app.features.prompt_generator.validator import PromptValidationError
from app.runtime import prompt_workflow_service, stream_session_store


@pytest.fixture
def client():
    return TestClient(main.app)


def test_root_page_contains_new_workflow_nodes(client):
    response = client.get("/")

    assert response.status_code == 200
    assert 'id="promptForm"' in response.text
    assert 'id="businessKnowledge"' in response.text
    assert 'id="iterationResults"' in response.text
    assert 'id="finalPrompt"' in response.text
    assert 'id="finalReportBtn"' in response.text
    assert 'id="finalJsonBtn"' in response.text
    assert "/static/assets/js/core/app.js" in response.text


def test_generate_prompt_returns_round_results(client, monkeypatch):
    async def fake_generate(job_input):
        return PromptResponse(
            initial_prompt="## 角色\nA\n## 任务目标\nB\n## 数据源\n{data_source}\n## 任务要求\nC\n## 输出格式\nD",
            final_prompt="## 角色\nA2\n## 任务目标\nB2\n## 数据源\n{data_source}\n## 任务要求\nC2\n## 输出格式\nD2",
            final_score=9.2,
            total_rounds=2,
            rounds=[
                RoundResult(
                    round=1,
                    prompt_source="initial_prompt",
                    prompt_label="初版提示词",
                    prompt_content="初版提示词内容",
                    test_results=[
                        PromptTestResult(
                            user_input="输入",
                            expected_output="输出",
                            generated_output="模型输出",
                        )
                    ],
                    evaluation=EvaluationResult(score=8.4, suggestions=["补强边界条件"]),
                )
            ],
        )

    monkeypatch.setattr(prompt_workflow_service, "generate", fake_generate)

    response = client.post(
        "/api/v1/generate-prompt",
        data={
            "businessKnowledge": "规则",
            "userInput": "输入",
            "expectedOutput": "输出",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["request_id"]
    assert response.headers["X-Request-ID"] == payload["request_id"]
    assert payload["final_score"] == 9.2
    assert payload["rounds"][0]["prompt_source"] == "initial_prompt"


def test_stream_api_emits_round_oriented_events(client, monkeypatch):
    async def fake_sleep(_):
        return None

    async def fake_stream(job_input, disconnect_checker, session_id=None):
        yield {"type": "status", "message": "正在整理业务规则并生成第 1 轮提示词。", "round": 1, "stage": "prompt"}
        yield {
            "type": "round_prompt",
            "round": 1,
            "prompt_source": "initial_prompt",
            "prompt_label": "初版提示词",
            "prompt_content": "初版提示词内容",
        }
        yield {
            "type": "test_result",
            "round": 1,
            "index": 1,
            "total": 1,
            "user_input": "输入",
            "expected_output": "输出",
            "generated_output": "模型输出",
        }
        yield {
            "type": "evaluation",
            "round": 1,
            "evaluation": {"score": 9.3, "suggestions": ["继续保持稳定性"]},
        }
        yield {
            "type": "round_complete",
            "round": 1,
            "prompt_source": "initial_prompt",
            "prompt_label": "初版提示词",
            "prompt_content": "初版提示词内容",
            "test_results": [
                {"user_input": "输入", "expected_output": "输出", "generated_output": "模型输出"}
            ],
            "evaluation": {"score": 9.3, "suggestions": ["继续保持稳定性"]},
        }
        yield {
            "type": "final_result",
            "final_prompt": "初版提示词内容",
            "final_score": 9.3,
            "total_rounds": 1,
            "rounds": [
                {
                    "round": 1,
                    "prompt_source": "initial_prompt",
                    "prompt_label": "初版提示词",
                    "prompt_content": "初版提示词内容",
                    "test_results": [
                        {"user_input": "输入", "expected_output": "输出", "generated_output": "模型输出"}
                    ],
                    "evaluation": {"score": 9.3, "suggestions": ["继续保持稳定性"]},
                }
            ],
        }

    monkeypatch.setattr(prompt_workflow_service, "stream", fake_stream)
    monkeypatch.setattr("app.api.v1.routes.prompt.asyncio.sleep", fake_sleep)

    session_response = client.post(
        "/api/v1/generate-prompt-stream",
        data={
            "businessKnowledge": "规则",
            "userInput": "输入",
            "expectedOutput": "输出",
            "client_id": "client-test",
        },
    )
    assert session_response.status_code == 200
    session_id = session_response.json()["session_id"]
    session_payload = stream_session_store.get(session_id)
    assert session_payload["client_id"] == "client-test"

    try:
        stream_response = client.get(
            f"/api/v1/generate-prompt-stream?session_id={session_id}&client_id=client-test"
        )
        assert stream_response.status_code == 200

        events = []
        for chunk in stream_response.text.split("\n\n"):
            if not chunk.startswith("data: "):
                continue
            events.append(json.loads(chunk[6:]))

        assert [event["type"] for event in events] == [
            "status",
            "round_prompt",
            "test_result",
            "evaluation",
            "round_complete",
            "final_result",
        ]
        assert events[1]["prompt_source"] == "initial_prompt"
        assert events[-1]["final_score"] == 9.3

        status_response = client.get(
            f"/api/v1/generate-prompt-stream/status?session_id={session_id}&client_id=client-test"
        )
        assert status_response.status_code == 200
        status_payload = status_response.json()
        assert status_payload["status"] == "completed"
        assert status_payload["terminal_payload"]["type"] == "final_result"
    finally:
        stream_session_store.remove(session_id)


def test_stream_api_retains_failure_status_for_frontend_fallback(client, monkeypatch):
    async def fake_stream(job_input, disconnect_checker, session_id=None):
        yield {"type": "status", "message": "正在生成第 7 轮提示词。", "round": 7, "stage": "prompt"}
        raise PromptValidationError("optimization 输出不符合结构要求：缺少 ## 输出格式")

    monkeypatch.setattr(prompt_workflow_service, "stream", fake_stream)

    session_response = client.post(
        "/api/v1/generate-prompt-stream",
        data={
            "businessKnowledge": "规则",
            "userInput": "输入",
            "expectedOutput": "输出",
        },
    )
    assert session_response.status_code == 200
    session_id = session_response.json()["session_id"]

    try:
        stream_response = client.get(f"/api/v1/generate-prompt-stream?session_id={session_id}")
        assert stream_response.status_code == 200

        events = []
        for chunk in stream_response.text.split("\n\n"):
            if not chunk.startswith("data: "):
                continue
            events.append(json.loads(chunk[6:]))

        assert [event["type"] for event in events] == ["status", "error"]
        assert "缺少 ## 输出格式" in events[-1]["message"]

        status_response = client.get(f"/api/v1/generate-prompt-stream/status?session_id={session_id}")
        assert status_response.status_code == 200
        status_payload = status_response.json()
        assert status_payload["status"] == "failed"
        assert "缺少 ## 输出格式" in status_payload["error_message"]
        assert status_payload["terminal_payload"]["type"] == "error"
    finally:
        stream_session_store.remove(session_id)


def test_stream_api_rejects_duplicate_session_claim(client):
    session_response = client.post(
        "/api/v1/generate-prompt-stream",
        data={
            "businessKnowledge": "规则",
            "userInput": "输入",
            "expectedOutput": "输出",
        },
    )
    assert session_response.status_code == 200

    session_id = session_response.json()["session_id"]
    claimed_status, payload = stream_session_store.claim(session_id)

    try:
        assert claimed_status == "processing"
        assert payload is not None

        response = client.get(f"/api/v1/generate-prompt-stream?session_id={session_id}")

        assert response.status_code == 409
        assert "不能重复消费" in response.json()["detail"]
    finally:
        stream_session_store.remove(session_id)


def test_cancel_stream_session_marks_session_canceled(client):
    session_response = client.post(
        "/api/v1/generate-prompt-stream",
        data={
            "businessKnowledge": "规则",
            "userInput": "输入",
            "expectedOutput": "输出",
        },
    )
    assert session_response.status_code == 200

    session_id = session_response.json()["session_id"]

    try:
        cancel_response = client.post(
            "/api/v1/generate-prompt-stream/cancel",
            data={"session_id": session_id},
        )

        assert cancel_response.status_code == 200
        assert cancel_response.json()["status"] == "canceled"

        stream_response = client.get(f"/api/v1/generate-prompt-stream?session_id={session_id}")
        assert stream_response.status_code == 409
        assert "canceled" in stream_response.json()["detail"]
    finally:
        stream_session_store.remove(session_id)
