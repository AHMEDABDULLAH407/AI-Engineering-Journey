"""PostgreSQL transactions for TaskFlow's v1 application operations."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select, text, true, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import aliased

from app.api_validation import APIProblem, invalid
from app.models import LocalSettings, ReminderClaimReceipt, ReminderConfig, ReminderOccurrence
from app.models import Task, TaskCreateRequest

REMINDER_FIELDS = ("mode", "offset_minutes", "explicit_date", "explicit_time", "explicit_time_zone", "explicit_at")


def wall_clock(session):
    return session.scalar(select(func.clock_timestamp()))


def iso(value):
    return value.isoformat() if value is not None else None


def utc_text(value):
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z") if value is not None else None


def reminder_view(config):
    if config is None:
        return None
    if config.mode == "relative":
        return {"mode": "relative", "offset_minutes": config.offset_minutes}
    recorded = datetime.combine(config.explicit_date, config.explicit_time)
    instant = config.explicit_at.astimezone(UTC).replace(tzinfo=None)
    offset_seconds = int((recorded - instant).total_seconds())
    hours, minutes = divmod(abs(offset_seconds) // 60, 60)
    offset = f"{'-' if offset_seconds < 0 else '+'}{hours:02}:{minutes:02}"
    return {"mode": "explicit", "date": iso(config.explicit_date),
            "time": config.explicit_time.isoformat(timespec="minutes"),
            "time_zone": config.explicit_time_zone, "utc_offset": offset}


def task_view(task, config):
    return {
        "id": str(task.id), "title": task.title, "priority": task.priority,
        "due_date": iso(task.due_date), "due_time": (
            task.due_time.isoformat(timespec="minutes") if task.due_time is not None else None
        ),
        "due_time_zone": task.due_time_zone, "due_at": utc_text(task.due_at),
        "completed": task.completed_at is not None, "completed_at": utc_text(task.completed_at),
        "created_at": utc_text(task.created_at), "updated_at": utc_text(task.updated_at),
        "reminder": reminder_view(config),
    }


def occurrence_view(row, include_state=True):
    data = {"id": str(row.id), "task_id": str(row.task_id), "scheduled_at": utc_text(row.scheduled_at)}
    if include_state:
        data["state"] = row.state
    return data


def locked_task(session, task_id, *, allow_deleted=False):
    row = session.scalar(select(Task).where(Task.id == task_id).with_for_update())
    if row is None or (row.deleted_at is not None and not allow_deleted):
        raise APIProblem(404, "task_not_found")
    return row


def read_task(session, task_id):
    result = session.execute(
        select(Task, ReminderConfig).outerjoin(ReminderConfig, ReminderConfig.task_id == Task.id)
        .where(Task.id == task_id, Task.deleted_at.is_(None))
    ).one_or_none()
    if result is None:
        raise APIProblem(404, "task_not_found")
    return task_view(*result)


def checkpoint(session, statement, order, limit, offset):
    # A scalar count joined to the page yields a total even for an empty page.
    filtered = statement.order_by(None).subquery()
    total = select(func.count().label("total")).select_from(filtered).subquery()
    page = statement.order_by(*order).limit(limit).offset(offset).subquery()
    return total, page


def list_tasks(session, filters, limit, offset):
    statement = select(Task).where(Task.deleted_at.is_(None), *filters)
    total, page = checkpoint(session, statement, (Task.created_at.desc(), Task.id.desc()), limit, offset)
    task = aliased(Task, page)
    rows = session.execute(
        select(total.c.total, task, ReminderConfig).select_from(total)
        .outerjoin(page, true()).outerjoin(ReminderConfig, ReminderConfig.task_id == task.id)
        .order_by(task.created_at.desc(), task.id.desc())
    ).all()
    return {"items": [task_view(row, config) for _, row, config in rows if row is not None],
            "total": rows[0][0], "limit": limit, "offset": offset}


def schedule_at(task, config):
    if isinstance(config, ReminderConfig):
        config = {name: getattr(config, name) for name in REMINDER_FIELDS}
    if config["mode"] == "explicit":
        return config["explicit_at"]
    if task.due_at is None:
        invalid("/body/reminder", "invalid_value")
    try:
        return task.due_at - timedelta(minutes=config["offset_minutes"])
    except OverflowError:
        invalid("/body/reminder", "utc_instant_out_of_range")


def cancel_pending(session, task_id):
    session.execute(update(ReminderOccurrence).where(
        ReminderOccurrence.task_id == task_id, ReminderOccurrence.state == "pending"
    ).values(state="cancelled"))


def set_schedule(session, task, old_config, config, now):
    if config is not None and task.completed_at is not None:
        invalid("/body/reminder", "invalid_value")
    if config is not None:
        scheduled = schedule_at(task, config)
        if scheduled <= now:
            invalid("/body/reminder", "invalid_value")
    cancel_pending(session, task.id)
    if config is None:
        if old_config is not None:
            session.delete(old_config)
        return None

    generation = session.scalar(select(func.max(ReminderOccurrence.generation)).where(
        ReminderOccurrence.task_id == task.id
    )) or 0
    generation = max(generation, old_config.generation if old_config is not None else 0) + 1
    if old_config is None:
        old_config = ReminderConfig(task_id=task.id)
        session.add(old_config)
    old_config.generation = generation
    for name in REMINDER_FIELDS:
        setattr(old_config, name, config.get(name))
    session.add(ReminderOccurrence(task_id=task.id, generation=generation, scheduled_at=scheduled))
    return old_config


def fingerprint(fields):
    deadline = [iso(fields[name]) if name != "due_time_zone" else fields[name]
                for name in ("due_date", "due_time", "due_time_zone", "due_at")]
    config = fields["reminder"]
    normalized = None if config is None else [config.get(name) for name in REMINDER_FIELDS]
    payload = json.dumps([fields["title"], fields["priority"], deadline, normalized],
                         ensure_ascii=False, separators=(",", ":"), default=iso)
    return hashlib.sha256(payload.encode()).digest()


def advisory_key(key):
    return int.from_bytes(hashlib.sha256(str(key).encode("ascii")).digest()[:8], "big", signed=True)


def create_task(session, key, fields):
    request_hash = fingerprint(fields)
    session.execute(select(func.pg_advisory_xact_lock(advisory_key(key))))
    saved = session.get(TaskCreateRequest, key)
    now = wall_clock(session)
    if saved is not None and saved.expires_at > now:
        if saved.request_hash != request_hash:
            raise APIProblem(409, "idempotency_conflict")
        return saved.response_body, saved.location
    if saved is not None:
        session.delete(saved)
        session.flush()

    values = dict(fields)
    requested_reminder = values.pop("reminder")
    task = Task(**values)
    session.add(task)
    session.flush()
    config = set_schedule(session, task, None, requested_reminder, now) if requested_reminder else None
    body = task_view(task, config)
    location = f"/api/v1/tasks/{task.id}"
    session.add(TaskCreateRequest(idempotency_key=key, request_hash=request_hash,
                                  response_body=body, location=location,
                                  expires_at=wall_clock(session) + timedelta(hours=24)))
    return body, location


def edit_task(session, task_id, fields):
    task = locked_task(session, task_id)
    config = session.get(ReminderConfig, task.id)
    changed = False
    deadline_changed = False
    for name, value in fields.items():
        if name != "reminder" and getattr(task, name) != value:
            setattr(task, name, value)
            changed = True
            deadline_changed |= name.startswith("due_")

    current = {name: getattr(config, name) for name in REMINDER_FIELDS} if config else None
    replacement = fields.get("reminder")
    if replacement is not None:
        replacement = {name: replacement.get(name) for name in REMINDER_FIELDS}
    changed_config = "reminder" in fields and replacement != current
    effective_config = replacement if changed_config else current
    if (deadline_changed or changed_config) and task.due_at is None and effective_config is not None:
        if effective_config["mode"] == "relative":
            invalid("/body/reminder", "invalid_value")
    if changed_config or (deadline_changed and config is not None and config.mode == "relative" and task.completed_at is None):
        config = set_schedule(session, task, config, replacement if changed_config else current, wall_clock(session))
        changed = True
    if changed:
        task.updated_at = wall_clock(session)
    session.flush()
    return task_view(task, config)


def complete_task(session, task_id):
    task = locked_task(session, task_id)
    if task.completed_at is None:
        task.completed_at = task.updated_at = wall_clock(session)
        cancel_pending(session, task.id)
    return task_view(task, session.get(ReminderConfig, task.id))


def delete_task(session, task_id):
    task = locked_task(session, task_id)
    task.deleted_at = task.updated_at = wall_clock(session)
    task.undo_expires_at = task.deleted_at + timedelta(seconds=30)
    task.deletion_id = uuid4()
    task.last_restored_deletion_id = None
    cancel_pending(session, task.id)
    return str(task.deletion_id), utc_text(task.undo_expires_at)


def restore_task(session, task_id, token):
    task = locked_task(session, task_id, allow_deleted=True)
    config = session.get(ReminderConfig, task.id)
    if task.deleted_at is None and task.last_restored_deletion_id == token:
        return task_view(task, config)
    now = wall_clock(session)
    if task.deleted_at is None or task.deletion_id != token or task.undo_expires_at <= now:
        raise APIProblem(409, "undo_unavailable")
    task.deleted_at = task.undo_expires_at = task.deletion_id = None
    task.last_restored_deletion_id = token
    task.updated_at = now
    if task.completed_at is None and config is not None and schedule_at(task, config) > now:
        fields = {name: getattr(config, name) for name in REMINDER_FIELDS}
        config = set_schedule(session, task, config, fields, now)
    return task_view(task, config)


def stats(session):
    row = session.execute(text("""
        SELECT s.display_time_zone AS time_zone,
               count(t.id) AS total,
               count(t.id) FILTER (WHERE t.completed_at IS NULL) AS pending,
               count(t.id) FILTER (WHERE t.completed_at IS NOT NULL) AS completed,
               count(t.id) FILTER (WHERE t.completed_at IS NULL AND
                   (t.due_at < statement_timestamp() OR
                    (t.due_at IS NULL AND t.due_date <
                     timezone(s.display_time_zone, statement_timestamp())::date))) AS overdue
        FROM local_settings s LEFT JOIN tasks t ON t.deleted_at IS NULL
        WHERE s.id=1 GROUP BY s.display_time_zone
    """)).mappings().one()
    return dict(row)


def preference(session, zone=None):
    row = session.get(LocalSettings, 1, with_for_update=zone is not None)
    if zone is not None:
        row.display_time_zone = zone
    return {"display_time_zone": row.display_time_zone}


def eligible_occurrences():
    return (select(ReminderOccurrence)
            .join(Task, Task.id == ReminderOccurrence.task_id)
            .join(ReminderConfig, (ReminderConfig.task_id == Task.id)
                  & (ReminderConfig.generation == ReminderOccurrence.generation))
            .where(Task.completed_at.is_(None), Task.deleted_at.is_(None)))


def list_reminders(session, state, limit, offset):
    statement = eligible_occurrences().where(ReminderOccurrence.state.in_(
        [state] if state else ["pending", "missed"]
    ))
    total, page = checkpoint(session, statement, (ReminderOccurrence.scheduled_at, ReminderOccurrence.id), limit, offset)
    occurrence = aliased(ReminderOccurrence, page)
    rows = session.execute(select(total.c.total, occurrence).select_from(total)
                           .outerjoin(page, true()).order_by(occurrence.scheduled_at, occurrence.id)).all()
    return {"items": [occurrence_view(row) for _, row in rows if row is not None],
            "total": rows[0][0], "limit": limit, "offset": offset}


def claim_reminders(session, key):
    now = wall_clock(session)
    expired = select(ReminderClaimReceipt.claim_id).where(
        ReminderClaimReceipt.expires_at <= now
    ).order_by(ReminderClaimReceipt.expires_at).limit(20).with_for_update(skip_locked=True)
    session.execute(delete(ReminderClaimReceipt).where(ReminderClaimReceipt.claim_id.in_(expired)))
    inserted = session.scalar(insert(ReminderClaimReceipt).values(
        claim_id=key, expires_at=now + timedelta(hours=24)
    ).on_conflict_do_nothing().returning(ReminderClaimReceipt.claim_id))
    if inserted is None:
        return {"items": []}

    due = eligible_occurrences().where(ReminderOccurrence.state == "pending", ReminderOccurrence.scheduled_at <= now)
    task_ids = select(Task.id).where(Task.id.in_(due.with_only_columns(ReminderOccurrence.task_id)))
    locked_ids = session.scalars(task_ids.order_by(Task.id).limit(40).with_for_update(skip_locked=True)).all()
    # Re-read eligible rows after locking their tasks.
    due = due.where(ReminderOccurrence.task_id.in_(locked_ids))
    cutoff = now - timedelta(minutes=10)
    order = (ReminderOccurrence.scheduled_at, ReminderOccurrence.id)
    for row in session.scalars(due.where(ReminderOccurrence.scheduled_at < cutoff).order_by(*order).limit(40)):
        row.state = "missed"
    to_claim = session.scalars(due.where(ReminderOccurrence.scheduled_at >= cutoff).order_by(*order).limit(20)).all()
    for row in to_claim:
        row.state, row.claim_id, row.claimed_at = "claimed", key, now
    return {"items": [occurrence_view(row, include_state=False) for row in to_claim]}


def snooze(session, occurrence_id):
    found = session.get(ReminderOccurrence, occurrence_id)
    if found is None:
        raise APIProblem(404, "route_not_found")
    task = locked_task(session, found.task_id, allow_deleted=True)
    session.refresh(found)
    config = session.get(ReminderConfig, task.id)
    if (task.deleted_at is not None or task.completed_at is not None or config is None
            or config.generation != found.generation or found.state != "claimed"):
        raise APIProblem(409, "reminder_unavailable")
    child = session.scalar(select(ReminderOccurrence).where(ReminderOccurrence.parent_occurrence_id == found.id))
    if child is None:
        child = ReminderOccurrence(task_id=task.id, generation=found.generation,
                                   parent_occurrence_id=found.id,
                                   scheduled_at=wall_clock(session) + timedelta(minutes=10))
        session.add(child)
        session.flush()
    return occurrence_view(child)
