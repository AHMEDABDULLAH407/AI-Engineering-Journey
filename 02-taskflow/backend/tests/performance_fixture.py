"""Manage synthetic fixtures only on the isolated taskflow_test runtime connection."""

import argparse
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy import delete, func, select, text

from app.database import database_engine, transaction
from app.models import ReminderClaimReceipt, ReminderConfig, ReminderOccurrence, Task, TaskCreateRequest

PREFIX = "[TF4BENCH] "


def run(action: str, claim_file: Path | None) -> None:
    engine = database_engine("test", "runtime")
    try:
        with transaction(engine) as session:
            identity = session.execute(text("SELECT current_database(), current_user")).one()
            if tuple(identity) != ("taskflow_test", "taskflow_test_app"):
                raise SystemExit("Refusing to change fixtures on a different database or role")
            if action == "cleanup":
                session.execute(delete(TaskCreateRequest).where(
                    TaskCreateRequest.response_body["title"].as_string().like(PREFIX + "%")
                ))
                session.execute(delete(Task).where(Task.title.like(PREFIX + "%")))
                if claim_file and claim_file.is_file():
                    claims = [UUID(value) for value in json.loads(claim_file.read_text(encoding="utf-8"))]
                    session.execute(delete(ReminderClaimReceipt).where(ReminderClaimReceipt.claim_id.in_(claims)))
                return
            if session.scalar(select(func.count()).select_from(Task)):
                raise SystemExit("The performance fixture requires an empty taskflow_test")
            now = datetime.now(UTC).replace(second=0, microsecond=0)
            for index in range(500):
                identifier = uuid5(NAMESPACE_URL, f"taskflow-test/phase4/{index}")
                due = now + timedelta(days=7 + index % 25)
                timed = index % 3 == 0
                session.add(Task(
                    id=identifier, title=f"{PREFIX}مهمة TaskFlow {index:03d}",
                    priority=("low", "medium", "high")[index % 3],
                    created_at=now - timedelta(minutes=index + 1), updated_at=now,
                    completed_at=now if index % 3 == 2 else None,
                    due_date=due.date() if index % 3 != 2 else None,
                    due_time=due.time() if timed else None,
                    due_time_zone="UTC" if timed else None, due_at=due if timed else None,
                ))
            session.flush()
            for index in range(0, 150, 3):
                identifier = uuid5(NAMESPACE_URL, f"taskflow-test/phase4/{index}")
                due = now + timedelta(days=7 + index % 25)
                session.add(ReminderConfig(task_id=identifier, generation=1, mode="relative", offset_minutes=0))
                session.add(ReminderOccurrence(task_id=identifier, generation=1, scheduled_at=due))
        print("Seeded 500 synthetic tasks and 50 pending reminders")
    finally:
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("seed", "cleanup"))
    parser.add_argument("--claims", type=Path)
    arguments = parser.parse_args()
    run(arguments.action, arguments.claims)
