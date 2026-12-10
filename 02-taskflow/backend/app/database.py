"""Local PostgreSQL connections and transaction boundaries."""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, URL
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db_diagnostics import DatabaseOperationError, database_diagnostic

Target = Literal["local", "test"]
Role = Literal["runtime", "migration"]


def database_engine(target: Target, role: Role) -> Engine:
    """Build an engine without an embedded password. libpq handles authentication."""
    if target not in {"local", "test"} or role not in {"runtime", "migration"}:
        raise ValueError("Invalid database target or role")

    host = os.getenv("TASKFLOW_DB_HOST", "127.0.0.1")
    if host not in {"127.0.0.1", "::1"}:
        raise ValueError("TaskFlow requires a numeric loopback database host")
    try:
        port = int(os.getenv("TASKFLOW_DB_PORT", "5432"))
    except ValueError:
        raise ValueError("Invalid TaskFlow database port") from None
    if not 1 <= port <= 65535:
        raise ValueError("Invalid TaskFlow database port")

    database = "taskflow_test" if target == "test" else "taskflow"
    user = f"{database}_{'migrator' if role == 'migration' else 'app'}"
    url = URL.create("postgresql+psycopg", username=user, host=host, port=port, database=database)
    connect_args = {
        "hostaddr": host,
        "connect_timeout": 5,
        "options": "-c timezone=UTC -c search_path=public",
    }
    passfile = os.getenv("PGPASSFILE")
    if passfile:
        connect_args["passfile"] = str(Path(passfile).expanduser())
    return create_engine(
        url,
        connect_args=connect_args,
        isolation_level="READ COMMITTED",
        hide_parameters=True,
        pool_pre_ping=True,
    )


@contextmanager
def transaction(engine: Engine) -> Iterator[Session]:
    """Commit a unit of work or roll it back and close its session."""
    try:
        with Session(engine, expire_on_commit=False) as session, session.begin():
            yield session
    except SQLAlchemyError as exc:
        diagnostic = database_diagnostic(exc, "transaction")
    else:
        return
    raise DatabaseOperationError(diagnostic) from None
