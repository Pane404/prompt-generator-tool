import time

from app.infrastructure.sessions.session_store import InMemorySessionStore


def test_claim_allows_pending_session_only_once():
    store = InMemorySessionStore(ttl_seconds=60)
    session_id = store.create({"job_input": {"business_knowledge": "规则"}})

    first_status, first_payload = store.claim(session_id)
    second_status, second_payload = store.claim(session_id)

    assert first_status == "processing"
    assert first_payload is not None
    assert first_payload["status"] == "processing"
    assert "claimed_at" in first_payload
    assert second_status == "processing"
    assert second_payload is None


def test_cancel_updates_pending_and_processing_sessions():
    store = InMemorySessionStore(ttl_seconds=60)

    pending_session = store.create({"job_input": {"business_knowledge": "规则"}})
    processing_session = store.create({"job_input": {"business_knowledge": "规则"}})
    store.claim(processing_session)

    assert store.cancel(pending_session) == "canceled"
    assert store.cancel(processing_session) == "canceled"
    assert store.get_status(pending_session) == "canceled"
    assert store.get_status(processing_session) == "canceled"


def test_cleanup_expired_removes_old_sessions():
    store = InMemorySessionStore(ttl_seconds=1)
    session_id = store.create({"job_input": {"business_knowledge": "规则"}})
    store.sessions[session_id]["created_at"] = time.time() - 5

    store.cleanup_expired()

    assert store.get(session_id) is None
