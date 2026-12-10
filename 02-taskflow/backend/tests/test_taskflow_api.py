"""Exercise the v1 REST contract against the dedicated PostgreSQL database."""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import delete, text

from app.database import database_engine, transaction
from app.main import create_app
from app.models import ReminderClaimReceipt, Task, TaskCreateRequest

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.postgresql,
    pytest.mark.skipif(os.getenv("TASKFLOW_RUN_POSTGRES_TESTS") != "1", reason="opt into taskflow_test"),
]
BASE = "/api/v1"
ORIGIN = "http://127.0.0.1:5173"


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def api():
    engine = database_engine("test", "runtime")
    task_keys, create_keys, claim_keys = set(), set(), set()
    with transaction(engine) as session:
        assert tuple(session.execute(text("SELECT current_database(), current_user")).one()) == (
            "taskflow_test", "taskflow_test_app"
        )
        zone = session.scalar(text("SELECT display_time_zone FROM local_settings WHERE id=1"))
    app = create_app(database=engine)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000",
            headers={"Origin": ORIGIN},
        ) as client:
            async def create(fields, key=None):
                key = key or uuid4()
                create_keys.add(key)
                reply = await client.post(BASE + "/tasks", json=fields, headers={"Idempotency-Key": str(key)})
                if reply.status_code == 201:
                    task_keys.add(UUID(reply.json()["id"]))
                return reply

            async def claim(key=None):
                key = key or uuid4()
                claim_keys.add(key)
                return await client.post(BASE + "/reminders/claim", json={"claim_id": str(key)})

            yield client, create, claim, engine
    finally:
        with transaction(engine) as session:
            session.execute(delete(Task).where(Task.id.in_(task_keys)))
            session.execute(delete(TaskCreateRequest).where(TaskCreateRequest.idempotency_key.in_(create_keys)))
            session.execute(delete(ReminderClaimReceipt).where(ReminderClaimReceipt.claim_id.in_(claim_keys)))
            session.execute(text("UPDATE local_settings SET display_time_zone=:zone WHERE id=1"), {"zone": zone})
        engine.dispose()


async def test_task_lifecycle_search_page_delete_restore_and_idempotency(api):
    client, create, _, _ = api
    key = uuid4()
    created = await create({"title": "  مراجعة %_  ", "due_date": "2027-02-15"}, key)
    assert created.status_code == 201, created.text
    original = created.json()
    path = created.headers["location"]
    assert original["title"] == "مراجعة %_" and original["priority"] == "medium"
    assert original["due_at"] is None and original["completed"] is False
    assert (await client.get(path)).json() == original
    assert (await create({"title": "مراجعة %_", "due_date": "2027-02-15", "priority": "medium"}, key)).json() == original
    assert (await create({"title": "different"}, key)).json()["code"] == "idempotency_conflict"
    assert (await create({"title": "مراجعة abc"})).status_code == 201

    query = {"q": "%_", "due_from": "2027-02-15", "due_to": "2027-02-15",
             "status": "pending", "priority": "medium", "limit": 1}
    result = await client.get(BASE + "/tasks", params=query)
    assert result.json() == {"items": [original], "total": 1, "limit": 1, "offset": 0}
    assert (await client.get(BASE + "/tasks", params={**query, "offset": 1})).json() == {
        "items": [], "total": 1, "limit": 1, "offset": 1,
    }
    edited = await client.patch(path, json={"priority": "high", "due_date": None})
    assert edited.json()["priority"] == "high" and edited.json()["due_date"] is None
    completed = await client.put(path + "/completion")
    assert completed.json()["completed_at"]
    assert (await client.put(path + "/completion")).json() == completed.json()

    removed = await client.delete(path)
    assert removed.status_code == 204 and removed.content == b""
    assert removed.headers["undo-until"].endswith("Z")
    assert (await client.get(path)).json()["code"] == "task_not_found"
    assert (await client.delete(path)).status_code == 404
    assert (await create({"title": "مراجعة %_", "due_date": "2027-02-15"}, key)).json() == original
    assert (await client.put(path + "/restoration", json={"deletion_id": str(uuid4())})).status_code == 409
    restored = await client.put(path + "/restoration", json={"deletion_id": removed.headers["undo-token"]})
    assert restored.status_code == 200 and restored.json()["id"] == original["id"]
    assert restored.json()["completed_at"] == completed.json()["completed_at"]


async def test_concurrent_idempotent_creation_and_preferences_stats(api):
    client, create, _, _ = api
    key = uuid4()
    style = {"title": "synthetic concurrent", "due_date": "2000-02-01"}
    first, second = await asyncio.gather(create(style, key), create(style, key))
    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    assert (await client.get(BASE + "/tasks", params={"q": "synthetic concurrent"})).json()["total"] == 1
    response = await client.patch(BASE + "/preferences", json={"display_time_zone": "Asia/Riyadh"})
    assert response.json() == {"display_time_zone": "Asia/Riyadh"}
    assert (await client.get(BASE + "/preferences")).json() == response.json()
    stats = (await client.get(BASE + "/stats")).json()
    assert stats["time_zone"] == "Asia/Riyadh" and stats["overdue"] >= 1
    assert stats["total"] == stats["pending"] + stats["completed"]


async def test_reminder_claim_replay_snooze_and_cancellation(api):
    client, create, claim, engine = api
    future = datetime.now(UTC) + timedelta(days=2)
    created = await create({
        "title": "synthetic reminder", "due_date": future.date().isoformat(),
        "due_time": future.strftime("%H:%M"), "due_time_zone": "UTC",
        "reminder": {"mode": "relative", "offset_minutes": 15},
    })
    assert created.status_code == 201, created.text
    task_id, path = UUID(created.json()["id"]), created.headers["location"]
    reminders = await client.get(BASE + "/reminders", params={"state": "pending"})
    scheduled = next(x for x in reminders.json()["items"] if x["task_id"] == str(task_id))
    assert scheduled["scheduled_at"].endswith("Z")
    page = await client.get(BASE + "/reminders", params={"state": "pending", "offset": 9999})
    assert page.json()["items"] == [] and page.json()["total"] >= 1
    with transaction(engine) as session:
        session.execute(text("UPDATE reminder_occurrences SET scheduled_at=clock_timestamp()-INTERVAL '1 minute' "
                             "WHERE task_id=:id"), {"id": task_id})

    key = uuid4()
    first, concurrent = await asyncio.gather(claim(key), claim())
    assert first.status_code == concurrent.status_code == 200
    combined = first.json()["items"] + concurrent.json()["items"]
    assert [x["id"] for x in combined].count(scheduled["id"]) == 1
    assert (await claim(key)).json() == {"items": []}

    snooze_path = f"{BASE}/reminders/{scheduled['id']}/snooze"
    a, b = await asyncio.gather(client.put(snooze_path), client.put(snooze_path))
    assert a.status_code == b.status_code == 200 and a.json() == b.json()
    lag = datetime.fromisoformat(a.json()["scheduled_at"]) - datetime.now(UTC)
    assert timedelta(minutes=9) < lag <= timedelta(minutes=10)
    assert (await client.put(path + "/completion")).status_code == 200
    assert (await client.put(snooze_path)).json()["code"] == "reminder_unavailable"
    with transaction(engine) as session:
        assert session.scalar(text("SELECT state FROM reminder_occurrences WHERE id=:id"),
                              {"id": UUID(a.json()["id"])}) == "cancelled"


async def test_completed_task_cannot_keep_relative_reminder_without_timed_deadline(api):
    client, create, _, _ = api
    future = datetime.now(UTC) + timedelta(days=2)
    created = await create({
        "title": "synthetic completed relative reminder", "due_date": future.date().isoformat(),
        "due_time": future.strftime("%H:%M"), "due_time_zone": "UTC",
        "reminder": {"mode": "relative", "offset_minutes": 15},
    })
    assert created.status_code == 201
    path = created.headers["location"]
    completed = await client.put(path + "/completion")
    assert completed.status_code == 200
    rejected = await client.patch(path, json={"due_date": None})
    assert rejected.status_code == 422
    assert rejected.json()["details"][0]["path"] == "/body/reminder"
    assert (await client.get(path)).json() == completed.json()
    cleared = await client.patch(path, json={"due_date": None, "reminder": None})
    assert cleared.status_code == 200
    assert cleared.json()["completed"] and cleared.json()["due_date"] is None


async def test_expired_undo_does_not_resurrect_task_even_before_cleanup(api):
    client, create, _, engine = api
    created = await create({"title": "synthetic expired undo"})
    assert created.status_code == 201
    path = created.headers["location"]
    removed = await client.delete(path)
    assert removed.status_code == 204
    with transaction(engine) as session:
        session.execute(text("""
            UPDATE tasks SET deleted_at=statement_timestamp()-INTERVAL '31 seconds',
                             undo_expires_at=statement_timestamp()-INTERVAL '1 second'
            WHERE id=:id
        """), {"id": UUID(created.json()["id"])})
    restore = await client.put(path + "/restoration", json={"deletion_id": removed.headers["undo-token"]})
    assert restore.status_code == 409
    assert restore.json()["code"] == "undo_unavailable"
    assert (await client.get(path)).status_code == 404


async def test_restore_rearms_future_reminder_and_claim_marks_missed(api):
    client, create, claim, engine = api
    future = datetime.now(UTC) + timedelta(days=2)
    created = await create({
        "title": "synthetic undo",
        "reminder": {"mode": "explicit", "date": future.date().isoformat(),
                     "time": future.strftime("%H:%M"), "time_zone": "UTC"},
    })
    assert created.status_code == 201, created.text
    task_id, path = UUID(created.json()["id"]), created.headers["location"]
    deleted = await client.delete(path)
    restore_payload = {"deletion_id": deleted.headers["undo-token"]}
    restored = await client.put(path + "/restoration", json=restore_payload)
    assert restored.status_code == 200 and restored.json()["reminder"]["mode"] == "explicit"
    assert (await client.put(path + "/restoration", json=restore_payload)).status_code == 200
    with transaction(engine) as session:
        assert session.scalar(text("SELECT count(*) FROM reminder_occurrences WHERE task_id=:id AND state='pending'"),
                              {"id": task_id}) == 1
        session.execute(text("UPDATE reminder_occurrences SET scheduled_at=clock_timestamp()-INTERVAL '11 minutes' "
                             "WHERE task_id=:id AND state='pending'"), {"id": task_id})
    assert all(x["task_id"] != str(task_id) for x in (await claim()).json()["items"])
    assert any(x["task_id"] == str(task_id) for x in (
        await client.get(BASE + "/reminders", params={"state": "missed"})
    ).json()["items"])


@pytest.mark.parametrize("payload,code", [
    ('{"title":"a","title":"b"}', "duplicate_field"),
    ('{"title":null}', "null_not_allowed"),
    ('{"title":17}', "invalid_type"),
    ('{"title":"a","due_at":"2027-01-01"}', "unexpected_field"),
    ('{"title":"a","due_date":"2027-02-29"}', "invalid_value"),
    ('{"title":"a","due_date":"2027-03-14","due_time":"02:30","due_time_zone":"America/New_York"}',
     "nonexistent_local_time"),
    ('{"title":"a","due_date":"2027-11-07","due_time":"01:30","due_time_zone":"America/New_York"}',
     "ambiguous_local_time"),
])
async def test_validation_uses_uniform_field_errors(api, payload, code):
    client, _, _, _ = api
    response = await client.post(BASE + "/tasks", content=payload,
                                 headers={"Content-Type": "application/json", "Idempotency-Key": str(uuid4())})
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert response.json()["details"][0]["code"] == code


async def test_transport_contract_and_openapi(api):
    client, _, _, _ = api
    assert (await client.get(BASE + "/tasks?limit=1&limit=2")).json()["details"][0]["code"] == "duplicate_field"
    assert (await client.get(BASE + "/tasks?due_from=2027-02-01&due_to=2027-01-01")).status_code == 422
    assert (await client.post(BASE + "/tasks", content="{}", headers={"Content-Type": "text/plain"})).status_code == 415
    assert (await client.post(BASE + "/tasks", content=b"x" * 16385)).status_code == 413
    assert (await client.request("DELETE", BASE + f"/tasks/{uuid4()}", content="x")).status_code == 422
    forbidden = await client.post(BASE + "/tasks", json={}, headers={"Origin": "https://example.invalid"})
    assert forbidden.status_code == 403 and forbidden.headers["x-request-id"]
    assert (await client.get(BASE + "/tasks", headers={"Host": "example.invalid"})).status_code == 400
    spec = (await client.get("/openapi.json")).json()
    create = spec["paths"][BASE + "/tasks"]["post"]
    assert create["requestBody"]["required"]
    assert create["parameters"][0]["name"] == "Idempotency-Key"
    assert create["responses"]["422"]["content"]["application/json"]["schema"]["$ref"].endswith("/APIError")
