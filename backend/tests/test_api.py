from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import app.main as main_module
from app.api import chat as chat_module
from app.api import health as health_module
from app.api import runs as runs_module


class _Acquire:
    def __init__(self, connection):
        self.connection = connection

    async def __aenter__(self):
        return self.connection

    async def __aexit__(self, exc_type, exc, traceback):
        return False


class _Pool:
    def __init__(self, connection):
        self.connection = connection

    def acquire(self):
        return _Acquire(self.connection)


@pytest.fixture
def client(monkeypatch):
    async def noop_db(*args, **kwargs):
        return None

    async def noop_seed(*args, **kwargs):
        return None

    monkeypatch.setattr(main_module, "init_db", noop_db)
    monkeypatch.setattr(main_module, "seed_if_empty", noop_seed)
    monkeypatch.setattr(main_module, "close_db", noop_db)

    with TestClient(main_module.app) as test_client:
        yield test_client


def test_get_item_by_id(client):
    response = client.get("/items/widget-1")

    assert response.status_code == 200
    assert response.json() == {"item_id": "widget-1"}


def test_health_returns_database_status(client, monkeypatch):
    class Connection:
        async def fetchval(self, query):
            assert query == "SELECT 1"
            return 1

    monkeypatch.setattr(
        health_module,
        "get_pool",
        lambda: _resolved_pool(_Pool(Connection())),
    )

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": True}


async def _resolved_pool(pool):
    return pool


def test_chat_rejects_missing_question(client):
    response = client.post("/chat", json={"session_id": "session-1"})

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "question"]


def test_chat_streams_context_tokens_and_done(client, monkeypatch):
    class FakeGraph:
        async def astream_events(self, state, version):
            assert state == {"question": "咨询流程是什么？"}
            assert version == "v2"
            yield {
                "event": "on_chain_end",
                "name": "retrieve",
                "data": {
                    "output": {
                        "retrieved_docs": [
                            {"chunk_id": 7, "content": "咨询流程包括需求沟通与方案确认。"},
                        ]
                    }
                },
            }
            for text in ("咨询", "流程"):
                yield {
                    "event": "on_chat_model_stream",
                    "data": {"chunk": type("Chunk", (), {"content": text})()},
                }

    class FakeTracer:
        def __init__(self):
            self.payload = None

        async def finish(self, **payload):
            self.payload = payload

    tracer = FakeTracer()
    monkeypatch.setattr(chat_module, "_graph", FakeGraph())
    monkeypatch.setattr(chat_module, "_tracer", tracer)

    response = client.post(
        "/chat",
        json={"question": "咨询流程是什么？", "session_id": "session-1"},
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "event: context" in response.text
    assert '"count": 1' in response.text
    assert "event: token" in response.text
    assert "咨询" in response.text
    assert "流程" in response.text
    assert "event: done" in response.text
    assert tracer.payload["session_id"] == "session-1"
    assert tracer.payload["question"] == "咨询流程是什么？"
    assert tracer.payload["answer"] == "咨询流程"
    assert tracer.payload["retrieved_chunk_ids"] == [7]


def test_chat_streams_error_event_when_graph_fails(client, monkeypatch):
    class FakeGraph:
        async def astream_events(self, state, version):
            raise RuntimeError("mock graph failure")
            yield

    monkeypatch.setattr(chat_module, "_graph", FakeGraph())
    monkeypatch.setattr(chat_module, "_tracer", type("Tracer", (), {"finish": noop_finish})())

    response = client.post("/chat", json={"question": "出错测试"})

    assert response.status_code == 200
    assert "event: error" in response.text
    assert "mock graph failure" in response.text


async def noop_finish(**payload):
    return None


def test_list_runs_returns_iso_timestamps(client, monkeypatch):
    class Row(dict):
        pass

    class Connection:
        async def fetch(self, query, limit):
            assert "LIMIT $1" in query
            assert limit == 5
            return [
                Row(
                    run_id="run-1",
                    session_id="session-1",
                    question="咨询流程",
                    answer="流程内容",
                    retrieved_chunk_ids=[3, 8],
                    ttfb_ms=120,
                    total_ms=450,
                    created_at=datetime(2026, 12, 17, 12, 30, tzinfo=timezone.utc),
                )
            ]

    monkeypatch.setattr(
        runs_module,
        "get_pool",
        lambda: _resolved_pool(_Pool(Connection())),
    )

    response = client.get("/runs?limit=5")

    assert response.status_code == 200
    assert response.json() == [
        {
            "run_id": "run-1",
            "session_id": "session-1",
            "question": "咨询流程",
            "answer": "流程内容",
            "retrieved_chunk_ids": [3, 8],
            "ttfb_ms": 120,
            "total_ms": 450,
            "created_at": "2026-12-17T12:30:00+00:00",
        }
    ]
