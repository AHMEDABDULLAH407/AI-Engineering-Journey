from sqlalchemy import delete, func, select

from app.database import transaction
from app.db_diagnostics import DatabaseOperationError
from app.models import Task, TaskCreateRequest
from app.task_service import advisory_key, wall_clock


def cleanup_expired(engine):
    """Bounded work that does not block active task or replay operations."""
    try:
        with transaction(engine) as session:
            now = wall_clock(session)
            tasks = select(Task.id).where(Task.undo_expires_at <= now).order_by(Task.id)
            tasks = tasks.limit(20).with_for_update(skip_locked=True)
            session.execute(delete(Task).where(Task.id.in_(tasks)))
            keys = session.scalars(select(TaskCreateRequest.idempotency_key).where(
                TaskCreateRequest.expires_at <= now
            ).order_by(TaskCreateRequest.expires_at).limit(20)).all()
            for key in keys:
                if session.scalar(select(func.pg_try_advisory_xact_lock(advisory_key(key)))):
                    session.execute(delete(TaskCreateRequest).where(
                        TaskCreateRequest.idempotency_key == key,
                        TaskCreateRequest.expires_at <= wall_clock(session),
                    ))
    except DatabaseOperationError:
        # Maintenance is best effort. Request transactions keep their invariants.
        return
