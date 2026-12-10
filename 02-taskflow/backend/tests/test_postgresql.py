"""Database foundation integration tests. All writes target taskflow_test."""

import os
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import delete, insert, inspect, select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from app.database import database_engine, transaction
from app.models import LocalSettings, ReminderClaimReceipt, ReminderConfig, ReminderOccurrence
from app.models import Task, TaskCreateRequest
from app.scheduling_time import resolve_instant

pytestmark = [
    pytest.mark.postgresql,
    pytest.mark.skipif(os.getenv("TASKFLOW_RUN_POSTGRES_TESTS") != "1", reason="opt into taskflow_test"),
]

REFERENCE = datetime(2027, 2, 15, 12, tzinfo=UTC)


@pytest.fixture(scope="module")
def engine():
    engine = database_engine("test", "runtime")
    try:
        with engine.connect() as connection:
            identity = connection.execute(text("SELECT current_database(), current_user")).one()
            assert tuple(identity) == ("taskflow_test", "taskflow_test_app")
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def session(engine):
    with Session(engine) as session:
        yield session
        session.rollback()


def task(session, **fields):
    row = Task(title="Phase 1B synthetic test", **fields)
    session.add(row)
    session.flush()
    return row


def rejected(session, row, sqlstate):
    with pytest.raises(IntegrityError) as exc, session.begin_nested():
        session.add(row)
        session.flush()
    assert exc.value.orig.sqlstate == sqlstate


def test_migrated_schema_and_runtime_boundary(engine):
    migrator = database_engine("test", "migration")
    try:
        with migrator.connect() as connection:
            assert connection.scalar(text("SELECT current_user")) == "taskflow_test_migrator"
            config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
            assert connection.scalar(text("SELECT version_num FROM alembic_version")) == (
                ScriptDirectory.from_config(config).get_current_head()
            )
            schema = inspect(connection)
            assert set(schema.get_table_names()) == {
                "alembic_version", "local_settings", "reminder_claim_receipts",
                "reminder_configurations", "reminder_occurrences", "task_create_requests", "tasks",
            }
            assert schema.get_pk_constraint("tasks")["constrained_columns"] == ["id"]
            assert schema.get_pk_constraint("reminder_configurations")["constrained_columns"] == ["task_id"]
            assert schema.get_pk_constraint("reminder_claim_receipts")["constrained_columns"] == ["claim_id"]
            indexes = {
                item["name"]: item
                for item in schema.get_indexes("reminder_occurrences")
            }
            assert indexes["uq_reminder_occurrences_primary"]["unique"]
            assert "postgresql_where" in indexes["uq_reminder_occurrences_primary"]["dialect_options"]
            assert "postgresql_where" in indexes["ix_reminder_occurrences_pending_at"]["dialect_options"]
            assert {idx["name"] for idx in schema.get_indexes("tasks")} == {
                "ix_tasks_created_at_id", "ix_tasks_due_date",
            }
            columns = {item["name"]: item["type"] for item in schema.get_columns("tasks")}
            assert str(columns["id"]) == "UUID"
            assert str(columns["due_date"]) == "DATE"
            assert not columns["due_time"].timezone
            assert all(columns[name].timezone for name in ("due_at", "created_at", "deleted_at"))
            for name in ("reminder_configurations", "reminder_occurrences"):
                assert any(
                    fk["referred_table"] == "tasks" and fk["options"]["ondelete"] == "CASCADE"
                    for fk in schema.get_foreign_keys(name)
                )
    finally:
        migrator.dispose()

    with engine.connect() as connection:
        assert connection.scalar(text("SHOW TimeZone")) == "UTC"
        assert connection.scalar(text(
            "SELECT NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls) "
            "FROM pg_roles WHERE rolname=current_user"
        ))
        assert not connection.scalar(text("SELECT has_database_privilege(current_user, 'taskflow', 'CONNECT')"))
        for statement in (
            "CREATE TABLE phase1b_runtime_probe (id integer)",
            "CREATE TEMP TABLE phase1b_runtime_probe (id integer)",
            "SELECT * FROM alembic_version",
            "DELETE FROM local_settings WHERE id=1",
        ):
            with pytest.raises(ProgrammingError) as exc, connection.begin_nested():
                connection.execute(text(statement))
            assert exc.value.orig.sqlstate == "42501"


def test_deadline_shapes_default_zone_and_utc(session):
    settings = session.get(LocalSettings, 1)
    assert settings.display_time_zone == "Asia/Riyadh"
    with pytest.raises(ValueError, match="Invalid IANA"):
        settings.display_time_zone = "invalid/zone"
    settings.display_time_zone = "America/New_York"
    due_date = date(2027, 2, 15)
    instant = resolve_instant(due_date, time(15), "Asia/Riyadh")
    no_deadline = task(session)
    date_only = task(session, due_date=due_date)
    timed = task(session, due_date=due_date, due_time=time(15), due_time_zone="Asia/Riyadh", due_at=instant)
    session.expire_all()
    assert no_deadline.id.version == 4 and no_deadline.priority == "medium"
    assert no_deadline.due_date is None and no_deadline.due_at is None
    assert date_only.due_date == due_date and date_only.due_time is None and date_only.due_at is None
    assert timed.due_at == REFERENCE and timed.due_at.utcoffset() == timedelta(0)
    assert timed.due_time_zone == "Asia/Riyadh" and timed.due_time == time(15)
    assert settings.display_time_zone == "America/New_York"


@pytest.mark.parametrize("fields", [
    {"due_time": time(12)},
    {"due_date": date(2027, 1, 1), "due_at": REFERENCE},
    {"priority": "urgent"},
    {"title": "   "},
    {"deleted_at": REFERENCE},
    {"deleted_at": REFERENCE, "undo_expires_at": REFERENCE + timedelta(seconds=29), "deletion_id": uuid4()},
])
def test_invalid_task_shape(session, fields):
    rejected(session, Task(**({"title": "synthetic"} | fields)), "23514")


def test_dst_overlap_round_trips_and_gap_is_rejected(session):
    overlap = date(2027, 11, 7)
    gap = date(2027, 3, 14)
    zone = "America/New_York"
    with pytest.raises(ValueError, match="nonexistent_local_time"):
        resolve_instant(gap, time(2, 30), zone)
    with pytest.raises(ValueError, match="ambiguous_local_time"):
        resolve_instant(overlap, time(1, 30), zone)
    with pytest.raises(ValueError, match="invalid_utc_offset"):
        resolve_instant(overlap, time(1, 30), zone, timedelta(hours=-3))
    rows = []
    for offset in (-4, -5):
        instant = resolve_instant(overlap, time(1, 30), zone, timedelta(hours=offset))
        rows.append(task(session, due_date=overlap, due_time=time(1, 30), due_time_zone=zone, due_at=instant))
    session.expire_all()
    assert rows[1].due_at - rows[0].due_at == timedelta(hours=1)
    assert rows[1].due_time == rows[0].due_time == time(1, 30)


def test_tombstone_expiry_and_restore_identity(session):
    row = task(session, due_date=date(2027, 2, 15))
    original_id = row.id
    token = uuid4()
    row.deleted_at = REFERENCE
    row.undo_expires_at = REFERENCE + timedelta(seconds=30)
    row.deletion_id = token
    session.flush()
    visible = select(Task).where(Task.id == original_id, Task.deleted_at.is_(None))
    assert session.scalar(visible) is None

    def eligible(now):
        return select(Task).where(
            Task.id == original_id, Task.deletion_id == token, Task.undo_expires_at > now
        ).with_for_update()

    assert session.scalar(eligible(REFERENCE + timedelta(seconds=30))) is None
    assert session.scalar(eligible(REFERENCE + timedelta(seconds=29))) is row
    row.deleted_at = row.undo_expires_at = row.deletion_id = None
    row.last_restored_deletion_id = token
    session.flush()
    assert session.scalar(visible).id == original_id
    assert row.due_date == date(2027, 2, 15)


def test_reminder_uniqueness_claim_and_snooze_scope(session):
    first = task(
        session, due_date=REFERENCE.date(), due_time=time(15),
        due_time_zone="Asia/Riyadh", due_at=REFERENCE,
    )
    other = task(session)
    rejected(session, ReminderConfig(task_id=uuid4(), generation=1, mode="relative", offset_minutes=5), "23503")
    rejected(session, ReminderConfig(task_id=first.id, generation=1, mode="relative", offset_minutes=7), "23514")
    rejected(session, ReminderConfig(task_id=first.id, generation=1, mode="explicit"), "23514")
    session.add(ReminderConfig(task_id=first.id, generation=1, mode="relative", offset_minutes=5))
    session.add(ReminderConfig(
        task_id=other.id, generation=1, mode="explicit",
        explicit_date=date(2027, 2, 15), explicit_time=time(15),
        explicit_time_zone="Asia/Riyadh", explicit_at=REFERENCE,
    ))
    session.flush()
    rejected(session, ReminderConfig(task_id=first.id, generation=2, mode="relative", offset_minutes=15), "23505")

    def occurrence(**changes):
        return ReminderOccurrence(**(
            {"task_id": first.id, "generation": 1, "scheduled_at": REFERENCE} | changes
        ))

    claim_id = uuid4()
    receipt = ReminderClaimReceipt(claim_id=claim_id, expires_at=REFERENCE + timedelta(hours=24))
    session.add(receipt)
    session.flush()
    with pytest.raises(IntegrityError) as duplicate_claim, session.begin_nested():
        session.execute(insert(ReminderClaimReceipt).values(claim_id=claim_id, expires_at=REFERENCE))
    assert duplicate_claim.value.orig.sqlstate == "23505"
    rejected(session, occurrence(state="claimed"), "23514")
    parent = occurrence(state="claimed", claim_id=claim_id, claimed_at=REFERENCE)
    session.add(parent)
    session.flush()
    rejected(session, occurrence(), "23505")
    rejected(session, occurrence(task_id=other.id, parent_occurrence_id=parent.id), "23503")

    child = occurrence(parent_occurrence_id=parent.id, scheduled_at=REFERENCE + timedelta(minutes=10))
    session.add(child)
    session.flush()
    rejected(session, occurrence(parent_occurrence_id=parent.id), "23505")
    session.delete(receipt)
    session.flush()
    assert parent.state == "claimed" and parent.claim_id == claim_id
    assert child.scheduled_at - parent.claimed_at == timedelta(minutes=10)

    child_id = child.id
    first_id = first.id
    session.execute(delete(Task).where(Task.id == first_id))
    session.expire_all()
    assert session.scalar(select(ReminderOccurrence.id).where(ReminderOccurrence.id == child_id)) is None
    assert session.scalar(select(ReminderConfig.task_id).where(ReminderConfig.task_id == first_id)) is None


def test_create_receipt_shape_and_survival_after_task_purge(session):
    row = task(session)

    def receipt(key, fingerprint):
        return TaskCreateRequest(
            idempotency_key=key, request_hash=fingerprint, response_body={"id": str(row.id)},
            location=f"/api/v1/tasks/{row.id}", expires_at=REFERENCE + timedelta(hours=24),
        )

    key = uuid4()
    rejected(session, receipt(key, b"short"), "23514")
    saved = receipt(key, b"x" * 32)
    session.add(saved)
    session.flush()
    with pytest.raises(IntegrityError) as duplicate_key, session.begin_nested():
        session.execute(insert(TaskCreateRequest).values(
            idempotency_key=key, request_hash=b"y" * 32, response_body={},
            location="/api/v1/tasks/synthetic", expires_at=REFERENCE,
        ))
    assert duplicate_key.value.orig.sqlstate == "23505"
    task_id = row.id
    session.delete(row)
    session.flush()
    session.expire(saved)
    assert saved.response_body["id"] == str(task_id)


def test_transaction_rolls_back_and_persists_across_sessions(engine):
    class ProbeFailure(Exception):
        pass

    rolled_back_id = uuid4()
    with pytest.raises(ProbeFailure), transaction(engine) as session:
        session.add(Task(id=rolled_back_id, title="synthetic rollback"))
        session.flush()
        raise ProbeFailure

    saved_id = uuid4()
    try:
        with transaction(engine) as session:
            assert session.get(Task, rolled_back_id) is None
            session.add(Task(id=saved_id, title="synthetic persistence"))
        with transaction(engine) as session:
            assert session.get(Task, saved_id).title == "synthetic persistence"
    finally:
        with transaction(engine) as session:
            session.execute(delete(Task).where(Task.id == saved_id))


def test_task_mutation_rolls_back_reminder_cancellation(session):
    row = task(session)
    reminder = ReminderOccurrence(task_id=row.id, generation=1, scheduled_at=REFERENCE)
    session.add(reminder)
    session.flush()

    with pytest.raises(RuntimeError, match="synthetic"), session.begin_nested():
        row.completed_at = REFERENCE
        reminder.state = "cancelled"
        session.flush()
        raise RuntimeError("synthetic")

    assert row.completed_at is None
    assert reminder.state == "pending"
    row.completed_at = REFERENCE
    reminder.state = "cancelled"
    session.flush()
    session.expire_all()
    assert row.completed_at == REFERENCE
    assert reminder.state == "cancelled"
