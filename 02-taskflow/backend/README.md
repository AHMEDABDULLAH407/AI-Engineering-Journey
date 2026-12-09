# TaskFlow API — Phase 1A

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

Phase 1A covers HTTP. Phase 1B covers PostgreSQL, SQLAlchemy, and Alembic.
Phase 1C covers integration testing and the original Phase 1 verification gate.
