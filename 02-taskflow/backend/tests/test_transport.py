"""Exercise the documented HTTP transport and capture actual server logs."""

import hashlib
import http.client
import json
import re
import socket
import subprocess
import sys
import time
from pathlib import Path
from uuid import UUID

import pytest

HOST = "127.0.0.1:8000"
ORIGIN = "http://127.0.0.1:5173"
CHILD = """
import socket
import sys
import threading
from pathlib import Path

import uvicorn
from fastapi import Request
from fastapi.responses import StreamingResponse
from app.main import create_app
from app.server import server_config

app = create_app()

@app.post("/audit/{item}")
async def fail(request: Request, item: str):
    assert await request.body() == b"audit_body_77"
    raise RuntimeError("audit_exception_77")

@app.get("/audit-stream/{item}")
async def fail_after_start(item: str):
    async def stream():
        yield b"first chunk"
        raise RuntimeError("audit_stream_exception_77")
    return StreamingResponse(stream(), media_type="text/plain")

with socket.socket() as listener:
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    server = uvicorn.Server(server_config(app, listener.getsockname()[1]))
    Path(sys.argv[1]).write_text(str(listener.getsockname()[1]), encoding="ascii")

    def wait_for_shutdown():
        sys.stdin.readline()
        server.should_exit = True

    threading.Thread(target=wait_for_shutdown, daemon=True).start()
    server.run(sockets=[listener])
"""


def send(port, method, target, headers, body=b""):
    with socket.create_connection(("127.0.0.1", port), timeout=5) as conn:
        head = "\r\n".join([f"{method} {target} HTTP/1.1", *headers, "Connection: close", "", ""])
        conn.sendall(head.encode("ascii") + body)
        response = http.client.HTTPResponse(conn)
        response.begin()
        return response.status, dict(response.getheaders()), response.read()


@pytest.fixture(scope="module")
def transport(tmp_path_factory):
    port_file = tmp_path_factory.mktemp("uvicorn") / "port"
    process = subprocess.Popen(
        [sys.executable, "-B", "-c", CHILD, str(port_file)],
        cwd=Path(__file__).resolve().parents[1],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and process.poll() is None:
            try:
                assigned_port = int(port_file.read_text(encoding="ascii"))
                status, _, _ = send(assigned_port, "GET", "/health", [f"Host: {HOST}"])
                if status == 200:
                    break
            except (OSError, ValueError, http.client.HTTPException):
                pass
            time.sleep(0.05)
        else:
            pytest.fail("Uvicorn did not become ready")
        expected_logs = []
        yield assigned_port, expected_logs
    finally:
        try:
            stdout, stderr = process.communicate(input="stop\n", timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate(timeout=5)
            raise
        assert process.returncode == 0, (stdout, stderr)
        logs = stdout + stderr
        for marker in ("audit_query_77", "audit_path_77", "audit_body_77", "audit_exception_77",
                       "audit_stream_exception_77", "audit_client_id_77",
                       "Traceback (most recent call last)", "Exception in ASGI application"):
            assert marker not in stdout and marker not in stderr
        assert re.search(
            r"HTTP request_id=[0-9a-f-]+ method=GET route=/health status_sent=200 outcome=complete code=-",
            logs,
        )
        for entry in expected_logs:
            assert entry in logs


@pytest.fixture
def port(transport):
    return transport[0]


@pytest.mark.parametrize("headers,code", [
    ([], None),
    ([f"Host: {HOST}", f"Host: {HOST}"], None),
    ([f"Host: {HOST}, example.invalid"], "invalid_host"),
    (["Host: example.invalid"], "invalid_host"),
    (["Host: example.invalid", f"X-Forwarded-Host: {HOST}", f"Forwarded: host={HOST}"], "invalid_host"),
])
def test_host_transport(port, headers, code):
    status, response_headers, body = send(port, "GET", "/health", headers)
    assert status == 400
    if code is None:
        assert response_headers["content-type"].startswith("text/plain")
    else:
        assert json.loads(body)["code"] == code


@pytest.mark.parametrize("origins", [
    [],
    [f"Origin: {ORIGIN}", f"Origin: {ORIGIN}"],
    ["Origin: http://127.0.0.1:8000"],
    [f"Origin: {ORIGIN}, http://example.invalid"],
    [f"X-Forwarded-Origin: {ORIGIN}", "Forwarded: proto=http;host=127.0.0.1:5173"],
])
def test_origin_transport(port, origins):
    status, _, body = send(port, "POST", "/health", [f"Host: {HOST}", *origins])
    assert status == 403
    assert json.loads(body)["code"] == "origin_forbidden"


def test_preflight_and_unknown_routes(port):
    headers = [f"Host: {HOST}", "Origin: http://example.invalid", "Access-Control-Request-Method: POST"]
    status, response_headers, body = send(port, "OPTIONS", "/health", headers)
    assert status == 405 and json.loads(body)["code"] == "method_not_allowed"
    assert not any(name.lower().startswith("access-control-allow-") for name in response_headers)
    status, _, body = send(port, "GET", "/audit_path_77", [f"Host: {HOST}"])
    assert status == 404 and json.loads(body)["code"] == "route_not_found"


def test_unexpected_error_preserves_contract(transport):
    port, expected_logs = transport
    body = b"audit_body_77"
    status, headers, response = send(
        port, "POST", "/audit/audit_path_77?q=audit_query_77",
        [f"Host: {HOST}", f"Origin: {ORIGIN}", f"Content-Length: {len(body)}"], body,
    )
    assert status == 500
    assert json.loads(response) == {
        "code": "internal_error", "message": "An unexpected error occurred.", "details": [],
    }


    request_id = headers["x-request-id"]
    assert UUID(request_id).version == 4
    context = "method=POST route=/audit/{item} status_sent=500"
    expected_logs.extend([
        f"HTTP error request_id={request_id} {context} code=internal_error",
        f"HTTP request_id={request_id} {context} outcome=failed code=internal_error",
    ])


def test_error_after_response_start_preserves_status_and_correlates_logs(transport):
    port, expected_logs = transport
    request = (
        "GET /audit-stream/audit_path_77?q=audit_query_77 HTTP/1.1\r\n"
        f"Host: {HOST}\r\nX-Request-ID: audit_client_id_77\r\nConnection: close\r\n\r\n"
    )
    with socket.create_connection(("127.0.0.1", port), timeout=5) as conn:
        conn.sendall(request.encode("ascii"))
        with conn.makefile("rb") as response:
            wire = response.read()

    headers, body = wire.split(b"\r\n\r\n", 1)
    assert headers.startswith(b"HTTP/1.1 200 ")
    assert wire.count(b"HTTP/1.1 ") == 1
    assert b"first chunk" in body
    assert not body.endswith(b"0\r\n\r\n")
    request_id = re.search(rb"(?im)^x-request-id: ([0-9a-f-]+)\r?$", headers)[1].decode()
    assert UUID(request_id).version == 4
    context = "method=GET route=/audit-stream/{item} status_sent=200"
    expected_logs.extend([
        f"HTTP error request_id={request_id} {context} code=response_failed_after_start",
        f"HTTP request_id={request_id} {context} outcome=failed code=response_failed_after_start",
    ])


def test_local_swagger_assets(port):
    headers = [f"Host: {HOST}"]
    status, response_headers, html = send(port, "GET", "/docs", headers)
    assert status == 200
    assert "connect-src 'self'" in response_headers["content-security-policy"]
    assert b'"validatorUrl": null' in html
    refs = re.findall(rb'(?:src|href)="([^"]+)"', html)
    assert len(refs) == 3
    assert all(ref.startswith(b"/docs/assets/") for ref in refs)
    asset_dir = Path(__file__).resolve().parents[1] / "app/static/swagger-ui"
    expected = dict(
        (filename, digest) for digest, filename in
        (line.split() for line in (asset_dir / "SHA256SUMS").read_text().splitlines())
    )
    for ref in refs:
        status, _, payload = send(port, "GET", ref.decode(), headers)
        assert status == 200
        assert hashlib.sha256(payload).hexdigest() == expected[ref.decode().rsplit("/", 1)[1]]
    status, _, schema = send(port, "GET", "/openapi.json", headers)
    assert status == 200 and "/health" in json.loads(schema)["paths"]

@pytest.mark.parametrize("phase", ["startup", "shutdown"])
def test_out_of_request_server_diagnostics_are_safe(phase):
    script = """
import asyncio
import sys
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from app.server import server_config

@asynccontextmanager
async def lifespan(app):
    if sys.argv[1] == "startup":
        raise RuntimeError("audit_lifespan_exception_77")
    asyncio.get_running_loop().call_later(0.2, setattr, server, "should_exit", True)
    yield
    raise RuntimeError("audit_lifespan_exception_77")

app = FastAPI(lifespan=lifespan)
server = uvicorn.Server(server_config(app, port=0))
server.run()
"""
    process = subprocess.run(
        [sys.executable, "-B", "-c", script, phase],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=10,
    )
    logs = process.stdout + process.stderr
    assert f"Server operation failed code=server_operation_failed phase={phase}" in logs
    assert f"Application {phase} failed" in logs
    for value in ("audit_lifespan_exception_77", "Traceback (most recent call last)", "request_id="):
        assert value not in logs
