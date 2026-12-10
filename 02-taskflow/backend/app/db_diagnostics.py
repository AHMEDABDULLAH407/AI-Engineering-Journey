"""Sanitized diagnostics for database operation boundaries."""

import re

from sqlalchemy.exc import SQLAlchemyError

from app.models import Base

SAFE_CONSTRAINTS = {
    item.name
    for table in Base.metadata.tables.values()
    for item in (*table.constraints, *table.indexes)
    if item.name
} | {"task_deadline_time", "reminder_explicit_time", "settings_display_zone"}


class DatabaseOperationError(RuntimeError):
    """A database failure that can be reported without row or connection data."""


def database_diagnostic(error: SQLAlchemyError, operation: str) -> str:
    original = getattr(error, "orig", None)
    state = getattr(original, "sqlstate", None)
    if not isinstance(state, str) or re.fullmatch(r"[A-Z0-9]{5}", state) is None:
        state = "unknown"
    constraint = getattr(getattr(original, "diag", None), "constraint_name", None)
    if constraint not in SAFE_CONSTRAINTS:
        constraint = "unknown"
    return f"database_operation_failed operation={operation} sqlstate={state} constraint={constraint}"
