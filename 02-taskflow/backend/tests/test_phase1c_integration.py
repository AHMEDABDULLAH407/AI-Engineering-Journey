"""Phase 1C HTTP and PostgreSQL integration checks."""

import os
import socket
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text

from app.database import database_engine, transaction
from app.db_diagnostics import DatabaseOperationError
from app.main import create_app

pytestmark = [
    pytest.mark.postgresql,
    pytest.mark.skipif(os.getenv("TASKFLOW_RUN_POSTGRES_TESTS") != "1", reason="opt into taskflow_test"),
]

BASE_URL = "http://127.0.0.1:8000"
ORIGIN = "http://127.0.0.1:5173"


def checked_session(session):
    identity = session.execute(text("SELECT current_database(), current_user")).one()
    if tuple(identity) != ("taskflow_test", "taskflow_test_app"):
        raise RuntimeError("Unexpected database identity")


@pytest.mark.anyio
@pytest.mark.parametrize("anyio_backend", ["asyncio"])
async def test_http_transaction_commit_rollback_and_connection_return(anyio_backend):
    engine = database_engine("test", "runtime")
    successful, rejected = uuid4(), uuid4()
    app = create_app()

    # Exercise the real middleware and connection boundary in a test-only route.
    @app.post("/phase1c-probe/{task_id}")
    def probe(task_id: str, fail: bool = False):
        with transaction(engine) as session:
            checked_session(session)
            session.execute(
                text("INSERT INTO tasks (id,title) VALUES (:id, 'synthetic HTTP integration')"),
                {"id": task_id},
            )
            if fail:
                session.execute(text("UPDATE tasks SET priority='invalid' WHERE id=:id"), {"id": task_id})
        return {"ok": True}

    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE_URL) as client:
            committed = await client.post(f"/phase1c-probe/{successful}", headers={"Origin": ORIGIN})
            failed = await client.post(f"/phase1c-probe/{rejected}?fail=true", headers={"Origin": ORIGIN})
        assert committed.status_code == 200
        assert failed.status_code == 500 and failed.json()["code"] == "internal_error"
        assert failed.headers["x-request-id"] != committed.headers["x-request-id"]
        assert "synthetic HTTP integration" not in failed.text
        assert engine.pool.checkedout() == 0
        with transaction(engine) as session:
            checked_session(session)
            ids = session.execute(text("SELECT id FROM tasks WHERE id IN (:a,:b)"),
                                  {"a": successful, "b": rejected}).scalars().all()
            assert ids == [successful]
    finally:
        with transaction(engine) as session:
            checked_session(session)
            session.execute(text("DELETE FROM tasks WHERE id IN (:a,:b)"),
                            {"a": successful, "b": rejected})
        engine.dispose()


def test_unavailable_postgresql_has_safe_diagnostics_and_releases_pool(monkeypatch):
    with socket.socket() as unavailable:
        unavailable.bind(("127.0.0.1", 0))
        monkeypatch.setenv("TASKFLOW_DB_PORT", str(unavailable.getsockname()[1]))
        monkeypatch.setenv("TASKFLOW_DB_HOST", "127.0.0.1")
        engine = database_engine("test", "runtime")
        try:
            with pytest.raises(DatabaseOperationError, match="operation=transaction") as issue:
                with transaction(engine) as session:
                    session.execute(text("SELECT 1"))
            assert "pgpass" not in str(issue.value)
            assert "connection refused" not in str(issue.value).lower()
            assert engine.pool.checkedout() == 0
        finally:
            engine.dispose()
