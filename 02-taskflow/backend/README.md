# TaskFlow API

Use CPython 3.13 on Windows or Linux. The commands assume the backend directory
is the current directory. Substitute the full path to Python 3.13 if the
Windows launcher does not list it.

## Recreate the environment

Windows (PowerShell):

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install pip==26.2.1
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.lock
.\.venv\Scripts\python.exe -m pip install --no-deps .
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest
```

Linux:

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install pip==26.2.1
.venv/bin/python -m pip install --only-binary=:all: -r requirements.lock
.venv/bin/python -m pip install --no-deps .
.venv/bin/python -m pip check
.venv/bin/python -m pytest
```

The lock lists exact versions for the runtime and test dependency graph. It
uses a platform marker for Windows-only Colorama. The project metadata pins
the isolated build backend. When updating dependencies, update the direct
pins and the resolved graph in a clean backend-only environment, check Linux
and Windows markers, then repeat the clean install and tests. Do not copy
packages from an unrelated environment.

## Run locally

```powershell
.\.venv\Scripts\python.exe -m app.server
```

On Linux, run `.venv/bin/python -m app.server`. Stop with Ctrl+C.

- Health: http://127.0.0.1:8000/health
- Swagger UI: http://127.0.0.1:8000/docs
- OpenAPI: http://127.0.0.1:8000/openapi.json

Health returns HTTP 200 with `{"status":"ok","version":"2.0.0"}` and reports
application liveness only. Use the supported launcher to keep the loopback
binding, disable Uvicorn's raw request access logging and proxy headers, and
retain safe startup, transport, and HTTP diagnostics.

### Request diagnostics

For each HTTP request that reaches the application, the server generates a
UUIDv4 and returns it in the X-Request-ID header. Incoming request IDs are
ignored. Use the response ID to find the completion record and any associated
error record. Records contain the method, matched route template, HTTP status
sent, outcome, and diagnostic code. They omit raw paths, query strings,
request bodies, untrusted headers, and exception messages and tracebacks.

A failure before headers produces the standard 500 error. A failure after
headers adds an error record with code response_failed_after_start and marks
the request outcome as failed while preserving the original status sent.
An interrupted response can end at the transport without a replacement
HTTP response. Startup and protocol failures can have safe server diagnostics
without a request ID when no application request exists.

The default API Host is exactly `127.0.0.1:8000`. Mutation methods require
exactly one Origin of `http://127.0.0.1:5173`. Reads, including Swagger UI,
need no Origin. The app grants no CORS permissions. Invalid HTTP rejected by
Uvicorn before ASGI, such as a missing or duplicate HTTP/1.1 Host, can return
a plain-text 400. This deployment is for a trusted personal machine and has
no authentication.

Swagger UI assets are local. See [source and update instructions](app/static/swagger-ui/SOURCE.md).

Phase 1A covers HTTP. Phase 1C remains the separate overall Phase 1 verification gate.


## PostgreSQL database foundation

Use PostgreSQL 19 on numeric loopback. The foundation was verified on Windows
with PostgreSQL 19.0 and Python 3.13. Keep production and disposable testing
separate. Health and Swagger remain available without a database connection.

| Target | Database | Migration login | Runtime login |
| --- | --- | --- | --- |
| local | taskflow | taskflow_migrator | taskflow_app |
| test | taskflow_test | taskflow_test_migrator | taskflow_test_app |

The database administrator provisions the databases with their dedicated
migration logins as owners. Revoke CONNECT and TEMP from PUBLIC on both
databases, grant the respective runtime login CONNECT only, and keep runtime
logins without CREATE privileges or role memberships granting DDL. The
migrations grant runtime access to TaskFlow tables only, including read and
display-zone update for the singleton preferences. Alembic metadata remains
accessible only to the migration role. PostgreSQL should listen only on
loopback. Use password authentication for the four roles.

### Connection settings

Application settings use TASKFLOW_DB_HOST (127.0.0.1 by default, or ::1) and
TASKFLOW_DB_PORT (5432 by default). Set TASKFLOW_MIGRATION_TARGET to test
explicitly before test migrations. This repository's Phase 1B verification
uses the disposable test database only. For a separately authorized local
deployment, select local explicitly. The migration runner verifies the
connected database and role before any DDL.

On Windows, add the installed PostgreSQL bin directory to the current shell
PATH and select the Python Psycopg implementation, which loads that libpq:

```powershell
$env:Path = "$env:ProgramFiles\PostgreSQL\19\bin;$env:Path"
$env:PSYCOPG_IMPL = 'python'
$env:TASKFLOW_MIGRATION_TARGET = 'test'
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic check
$env:TASKFLOW_RUN_POSTGRES_TESTS = '1'
$env:TASKFLOW_API_TARGET = 'test'
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m pip check
```

On Linux use the same environment flags with `.venv/bin/python` and the
locked binary Psycopg distribution. On both platforms run Alembic from the
backend checkout. The optional PostgreSQL tests require a migrated, dedicated
test database and use synthetic rows. Without the opt-in flag, pytest runs
the HTTP suite and skips the database suite. Keep the test flag off in other
environments. The migration chain supports a base date-only schema, scheduling,
and database time validation. The lifecycle test exercises transactional DDL
and rolls it back on the dedicated test database. It requires its business
tables to be empty. Downgrade locks affected tables before changing the schema.
It refuses to proceed if the target revision cannot preserve existing data,
including deletion and restore state, timed fields, reminder data, and a
changed display-zone preference. Dropping the base schema requires empty task
and idempotency tables. Run downgrade testing only on the disposable database.

Libpq uses the default password file (Windows
`%APPDATA%\postgresql\pgpass.conf`, Linux `~/.pgpass`) or a private file
specified by PGPASSFILE. Match exact host, port, database and login. Keep it
outside this repository and restrict reading to the account launching the
process and essential OS administrators (mode 0600 on Linux). Use no
passwords in URLs, .env.example, command-line arguments or logs. The
environment file example documents non-secret options. The application
does not automatically read .env files. Set the connection parameters in the
shell or via your local process launcher.

If Psycopg cannot load libpq on Windows, check the PostgreSQL bin directory
and ensure its architecture matches Python. If a connection fails, check the
loopback listener, password-file path and permissions, and the matching
account and database. If the migration role receives a permission error,
check database ownership and CREATE privilege on the intended schema.
Avoid printing credentials or raw connection configuration.

The schema stores calendar dates as DATE and session instants as TIMESTAMPTZ
in UTC. Asia/Riyadh is the initial display zone. Python zoneinfo and pinned
tzdata handle IANA wall-time resolution, including ambiguous and nonexistent
times. Values whose UTC instants exceed the Python datetime range are
rejected explicitly. PostgreSQL triggers validate IANA names and round-trip
changed wall times to the submitted UTC instant. They accept either matching
instant within a DST overlap and reject nonexistent times. The database
uses its installed time-zone rules as the final write check. Python normally
uses OS zone data and falls back to the pinned tzdata package. If the two
sources disagree, the write fails rather than silently shifting the instant.
Unchanged timed values are not revalidated by updates to other fields, and
a time-zone package upgrade does not rewrite stored instants. The integrity
migration validates existing values before installing the triggers.

Transaction failures roll back and produce a sanitized DatabaseOperationError.
Report its message without traceback at command or logging boundaries. Alembic
reports a safe operation, SQLSTATE and allowlisted constraint when known.
Do not log raw driver exceptions or values. PostgreSQL server-side logging
is administered separately and is outside these application diagnostics.

A 30-second tombstone, reminder generation and snooze uniqueness, claim
receipts, settings, and create-request idempotency records are persisted.

## Local REST API

Open the locally hosted Swagger UI at http://127.0.0.1:8000/docs or read
`/openapi.json`. The `/api/v1` routes cover tasks, statistics, display-zone
preferences, and foreground reminder polling and snoozing. Start the API
with the existing local launcher after provisioning its runtime role and
applying the migrations as the migration role. The API selects the local
database by default. Set `TASKFLOW_API_TARGET=test` in test processes to
select the dedicated test database and runtime role.

Supply a fresh UUIDv4 `Idempotency-Key` for each create operation and reuse
it for retries of that operation within 24 hours. To undo deletion, save
the returned deletion ID and send it before the server's 30-second deadline.
Use one fresh UUIDv4 claim ID per reminder poll and reuse it for retries.
An accepted claim counts as a delivery attempt even if its response is
lost. Browser notification delivery and storage of theme, accent, and
sound preferences belong to the frontend.
