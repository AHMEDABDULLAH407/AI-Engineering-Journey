"""Permanent regression probes for the disposable PostgreSQL database."""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from queue import Queue
from time import monotonic, sleep
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from alembic.util import CommandError
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.database import database_engine
from app.scheduling_time import resolve_instant

pytestmark = [
    pytest.mark.postgresql,
    pytest.mark.skipif(os.getenv("TASKFLOW_RUN_POSTGRES_TESTS") != "1", reason="opt into taskflow_test"),
]

BACKEND = Path(__file__).resolve().parents[1]
BASE = "0001_taskflow_base"
SCHEDULING = "0002_taskflow_scheduling"
BUSINESS_TABLES = (
    "reminder_occurrences", "reminder_configurations", "reminder_claim_receipts",
    "task_create_requests", "tasks",
)


def checked_connection(connection, user):
    identity = connection.execute(text("SELECT current_database(), current_user")).one()
    if tuple(identity) != ("taskflow_test", user):
        raise RuntimeError("Refusing to run a regression against an unexpected database or role")
    connection.exec_driver_sql("SET LOCAL lock_timeout = '5s'")


@pytest.fixture
def runtime():
    engine = database_engine("test", "runtime")
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def migration():
    engine = database_engine("test", "migration")
    try:
        with engine.connect() as connection, connection.begin() as tx:
            checked_connection(connection, "taskflow_test_migrator")
            try:
                yield connection
            finally:
                tx.rollback()
    finally:
        engine.dispose()


@pytest.mark.parametrize("statement", [
    """INSERT INTO tasks (title, due_date, due_time, due_time_zone, due_at)
       VALUES ('synthetic', DATE '2027-02-15', TIME '15:00', 'Asia/Riyadh',
               TIMESTAMPTZ '2027-02-15 08:00+00')""",
    "UPDATE local_settings SET display_time_zone='invalid/review_zone' WHERE id=1",
    """INSERT INTO tasks (title, due_date, due_time, due_time_zone, due_at)
       VALUES ('synthetic', DATE '2027-03-14', TIME '02:30', 'America/New_York',
               TIMESTAMPTZ '2027-03-14 07:30+00')""",
    """WITH fixture AS (INSERT INTO tasks (title) VALUES ('synthetic') RETURNING id)
       INSERT INTO reminder_configurations
           (task_id, generation, mode, explicit_date, explicit_time, explicit_time_zone, explicit_at)
       SELECT id, 1, 'explicit', DATE '2027-02-15', TIME '15:00', 'Asia/Riyadh',
              TIMESTAMPTZ '2027-02-15 08:00+00' FROM fixture""",
])
def test_direct_sql_rejects_invalid_time_data(runtime, statement):
    with runtime.connect() as connection, connection.begin():
        checked_connection(connection, "taskflow_test_app")
        with pytest.raises(IntegrityError) as exc, connection.begin_nested():
            connection.exec_driver_sql(statement)
        assert exc.value.orig.sqlstate == "23514"


@pytest.mark.parametrize("day,wall,zone", [
    (date.min, time.min, "Asia/Riyadh"),
    (date.max, time(23, 59), "America/New_York"),
])
def test_out_of_range_utc_is_a_validation_error(day, wall, zone):
    with pytest.raises(ValueError, match="utc_instant_out_of_range"):
        resolve_instant(day, wall, zone)


def revision(revision_id):
    config = Config(str(BACKEND / "alembic.ini"))
    return ScriptDirectory.from_config(config).get_revision(revision_id).module


@pytest.mark.parametrize("unsafe", [
    """INSERT INTO tasks (title, deleted_at, undo_expires_at, deletion_id)
       VALUES ('synthetic', now(), now() + INTERVAL '30 seconds', gen_random_uuid())""",
    """INSERT INTO tasks (title, due_date, due_time, due_time_zone, due_at)
       VALUES ('synthetic', DATE '2027-02-15', TIME '15:00', 'Asia/Riyadh',
               TIMESTAMPTZ '2027-02-15 12:00+00')""",
    "UPDATE local_settings SET display_time_zone='UTC' WHERE id=1",
    "INSERT INTO reminder_claim_receipts VALUES (gen_random_uuid(), now())",
    """WITH fixture AS (INSERT INTO tasks (title) VALUES ('synthetic') RETURNING id)
       INSERT INTO reminder_configurations
           (task_id, generation, mode, explicit_date, explicit_time, explicit_time_zone, explicit_at)
       SELECT id, 1, 'explicit', DATE '2027-02-15', TIME '15:00', 'Asia/Riyadh',
              TIMESTAMPTZ '2027-02-15 12:00+00' FROM fixture""",
    """WITH fixture AS (INSERT INTO tasks (title) VALUES ('synthetic') RETURNING id)
       INSERT INTO reminder_occurrences (task_id, generation, scheduled_at)
       SELECT id, 1, now() FROM fixture""",
    "INSERT INTO tasks (title, last_restored_deletion_id) VALUES ('synthetic', gen_random_uuid())",
])
def test_unsafe_downgrade_rejected_without_losing_state(migration, unsafe):
    migration.exec_driver_sql(unsafe)
    is_deleted = "undo_expires_at" in unsafe
    with pytest.raises(CommandError, match="unsafe_downgrade"), migration.begin_nested():
        with Operations.context(MigrationContext.configure(migration)):
            revision(SCHEDULING).downgrade()
    assert "deleted_at" in {column["name"] for column in inspect(migration).get_columns("tasks")}
    if is_deleted:
        assert migration.scalar(text("SELECT count(*) FROM tasks WHERE deleted_at IS NOT NULL")) >= 1


def test_database_operational_output_redacts_rejected_row():
    source = """
from sqlalchemy import text
from app.database import database_engine, transaction

engine = database_engine('test', 'runtime')
try:
    with transaction(engine) as connection:
        identity = connection.execute(text('SELECT current_database(),current_user')).one()
        if tuple(identity) != ('taskflow_test', 'taskflow_test_app'):
            raise RuntimeError('Unexpected test identity')
        connection.execute(text("INSERT INTO tasks (title,priority) VALUES (:title, 'bad')"),
                           {'title': 'private_regression_title_33'})
finally:
    engine.dispose()
"""
    result = subprocess.run(
        [sys.executable, "-B", "-c", source], cwd=BACKEND,
        capture_output=True, text=True, timeout=20,
    )
    assert result.returncode != 0
    diagnostics = result.stdout + result.stderr
    assert "23514" in diagnostics and "ck_tasks_priority" in diagnostics
    assert "private_regression_title_33" not in diagnostics
    assert "Failing row" not in diagnostics



def test_clean_base_upgrade_safe_downgrade_and_reupgrade(migration):
    for table in BUSINESS_TABLES:
        if migration.scalar(text(f"SELECT EXISTS (SELECT 1 FROM {table})")):
            pytest.fail("The disposable migration test requires empty business tables")
    script = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini")))
    head = script.get_current_head()
    assert migration.scalar(text("SELECT version_num FROM alembic_version")) == head
    base, scheduling, integrity = (revision(item) for item in (BASE, SCHEDULING, head))
    key = uuid4()
    day = date(2027, 2, 15)
    with Operations.context(MigrationContext.configure(migration)):
        integrity.downgrade()
        scheduling.downgrade()
        base.downgrade()
        assert inspect(migration).get_table_names(schema="public") == ["alembic_version"]

        base.upgrade()
        migration.execute(
            text("INSERT INTO tasks (id, title, due_date) VALUES (:id, 'synthetic', :day)"),
            {"id": key, "day": day},
        )
        with pytest.raises(CommandError, match="unsafe_downgrade"), migration.begin_nested():
            base.downgrade()

        scheduling.upgrade()
        integrity.upgrade()
        assert migration.execute(text(
            "SELECT id, due_date, due_at, deleted_at FROM tasks"
        )).one() == (key, day, None, None)

        integrity.downgrade()
        scheduling.downgrade()
        assert migration.execute(text("SELECT id, due_date FROM tasks")).one() == (key, day)
        scheduling.upgrade()
        integrity.upgrade()
        assert migration.execute(text(
            "SELECT id, due_date, due_at, deleted_at FROM tasks"
        )).one() == (key, day, None, None)


def test_concurrent_claim_waits_then_rejects_duplicate(runtime):
    key = uuid4()
    params = {"id": key, "expires": datetime.now(UTC) + timedelta(days=1)}
    insert = text("INSERT INTO reminder_claim_receipts (claim_id, expires_at) VALUES (:id, :expires)")
    pids = Queue()

    def second_claim():
        with runtime.connect() as connection, connection.begin():
            checked_connection(connection, "taskflow_test_app")
            pids.put(connection.scalar(text("SELECT pg_backend_pid()")))
            try:
                with connection.begin_nested():
                    connection.execute(insert, params)
            except IntegrityError as exc:
                return exc.orig.sqlstate
            return "inserted"

    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            with runtime.connect() as first, runtime.connect() as monitor:
                with first.begin():
                    checked_connection(first, "taskflow_test_app")
                    owner_pid = first.scalar(text("SELECT pg_backend_pid()"))
                    first.execute(insert, params)
                    contender = executor.submit(second_claim)
                    contender_pid = pids.get(timeout=4)
                    assert contender_pid != owner_pid
                    deadline = monotonic() + 4
                    while monotonic() < deadline:
                        if monitor.scalar(text(
                            "SELECT :owner = ANY(pg_blocking_pids(:contender))"
                        ), {"owner": owner_pid, "contender": contender_pid}):
                            break
                        sleep(0.02)
                    else:
                        pytest.fail("Second claim never waited for the first transaction")
                assert contender.result(timeout=6) == "23505"
    finally:
        with runtime.begin() as connection:
            checked_connection(connection, "taskflow_test_app")
            connection.execute(
                text("DELETE FROM reminder_claim_receipts WHERE claim_id=:id"), {"id": key}
            )


def test_utc_calendar_edge_values_that_are_representable():
    assert resolve_instant(date.min, time.min, "UTC") == datetime.min.replace(tzinfo=UTC)
    assert resolve_instant(date.max, time.max, "UTC") == datetime.max.replace(tzinfo=UTC)


def test_alembic_connection_failure_uses_safe_cli_output():
    # A PostgreSQL connection to a closed ephemeral loopback port is safe.
    import socket

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        result = subprocess.run(
            [sys.executable, "-B", "-m", "alembic", "current"], cwd=BACKEND,
            env={**os.environ, "TASKFLOW_MIGRATION_TARGET": "test", "TASKFLOW_DB_PORT": str(port)},
            capture_output=True, text=True, timeout=15,
        )
    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "database_operation_failed operation=migration" in output
    assert "Traceback" not in output
    assert "Connection refused" not in output



def test_historical_time_survives_unrelated_update_after_zone_rule_change(migration):
    key = uuid4()
    # Simulate a row that was valid under rules older than this PostgreSQL install.
    migration.exec_driver_sql("ALTER TABLE public.tasks DISABLE TRIGGER taskflow_validate_deadline")
    old_instant = migration.execute(text("""
        INSERT INTO tasks (id,title,due_date,due_time,due_time_zone,due_at)
        VALUES (:id,'synthetic older rules',DATE '2027-02-15',TIME '15:00',
                'Asia/Riyadh',TIMESTAMPTZ '2027-02-15 11:00+00') RETURNING due_at
    """), {"id": key}).scalar_one()
    migration.exec_driver_sql("ALTER TABLE public.tasks ENABLE TRIGGER taskflow_validate_deadline")

    for statement in (
        "UPDATE tasks SET title='synthetic renamed' WHERE id=:id RETURNING due_at",
        "UPDATE tasks SET due_at=due_at WHERE id=:id RETURNING due_at",
    ):
        assert migration.execute(text(statement), {"id": key}).scalar_one() == old_instant

    with pytest.raises(IntegrityError) as error, migration.begin_nested():
        migration.execute(text("UPDATE tasks SET due_time=TIME '15:01' WHERE id=:id"), {"id": key})
    assert error.value.orig.sqlstate == "23514"
