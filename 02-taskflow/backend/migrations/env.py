"""Run ordered PostgreSQL migrations on an explicitly selected database."""

import os

from alembic import context
from alembic.util import CommandError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.database import database_engine
from app.db_diagnostics import database_diagnostic
from app.models import Base

if context.is_offline_mode():
    raise CommandError("TaskFlow migrations require a live PostgreSQL connection")

target = os.getenv("TASKFLOW_MIGRATION_TARGET")
if target not in {"local", "test"}:
    raise CommandError("Set TASKFLOW_MIGRATION_TARGET to local or test explicitly")

engine = None
try:
    engine = database_engine(target, "migration")
    with engine.connect() as connection:
        expected_database = "taskflow_test" if target == "test" else "taskflow"
        expected_role = f"{expected_database}_migrator"
        with connection.begin():
            actual = connection.execute(text("SELECT current_database(), current_user")).one()
            if tuple(actual) != (expected_database, expected_role):
                raise CommandError("Unexpected PostgreSQL migration database or role")

        context.configure(connection=connection, target_metadata=Base.metadata, compare_server_default=True)
        with context.begin_transaction():
            context.run_migrations()
except SQLAlchemyError as exc:
    raise CommandError(database_diagnostic(exc, "migration")) from None
except ValueError:
    raise CommandError("database_operation_failed operation=migration code=invalid_configuration") from None
except ImportError:
    raise CommandError("database_operation_failed operation=migration code=driver_unavailable") from None
finally:
    if engine is not None:
        engine.dispose()
