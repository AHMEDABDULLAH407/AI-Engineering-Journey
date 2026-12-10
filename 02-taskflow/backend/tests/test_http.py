import asyncio
from uuid import UUID

import httpx
import pytest

from app.config import Settings
from app.main import create_app

BASE_URL = "http://127.0.0.1:8000"
UI_ORIGIN = "http://127.0.0.1:5173"


pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def http_client(app, *, raise_app_exceptions=True):
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=raise_app_exceptions)
    return httpx.AsyncClient(transport=transport, base_url=BASE_URL)


@pytest.fixture
async def client():
    async with http_client(create_app()) as client:
        yield client


async def test_health_returns_liveness_and_version(client):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"status": "ok", "version": "2.0.0"}


async def test_openapi_and_swagger(client):
    response = await client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert schema["info"]["title"] == "TaskFlow API"
    assert schema["info"]["version"] == "2.0.0"
    assert set(schema["paths"]) == {
        "/health", "/api/v1/tasks", "/api/v1/tasks/{task_id}",
        "/api/v1/tasks/{task_id}/completion", "/api/v1/tasks/{task_id}/restoration",
        "/api/v1/stats", "/api/v1/preferences", "/api/v1/reminders",
        "/api/v1/reminders/claim", "/api/v1/reminders/{occurrence_id}/snooze",
    }
    responses = schema["paths"]["/health"]["get"]["responses"]
    assert responses["200"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/HealthResponse"
    )
    assert responses["400"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/APIError"
    )
    assert set(schema["components"]["schemas"]["APIError"]["required"]) == {
        "code", "message", "details"
    }
    docs = await client.get("/docs")
    assert docs.status_code == 200
    assert "SwaggerUIBundle" in docs.text
    assert "/openapi.json" in docs.text


async def test_factory_creates_isolated_apps():
    first = create_app()
    second = create_app(Settings(api_host="127.0.0.1:9000"))
    assert first is not second
    async with http_client(first) as default_client:
        assert (await default_client.get("/health")).status_code == 200
    async with http_client(second) as custom_client:
        assert (await custom_client.get("/health")).status_code == 400
        assert (await custom_client.get("http://127.0.0.1:9000/health")).status_code == 200


@pytest.mark.parametrize("path", ["/unknown", "/api/v1/unknown"])
async def test_unknown_route_uses_standard_error(client, path):
    response = await client.get(path)
    assert response.status_code == 404
    assert response.json() == {
        "code": "route_not_found",
        "message": "The route was not found.",
        "details": [],
    }


@pytest.mark.parametrize("hosts", [
    [("host", "example.org")],
    [("host", "127.0.0.1")],
    [("host", "")],
    [("host", "127.0.0.1:8000"), ("host", "127.0.0.1:8000")],
])
async def test_bad_host_rejected_even_with_forwarded_host(client, hosts):
    response = await client.get(
        "/docs", headers=[*hosts, ("x-forwarded-host", "127.0.0.1:8000")]
    )
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_host"
    assert response.json()["details"] == []


async def test_missing_host(client):
    request = httpx.Request("GET", BASE_URL + "/health")
    del request.headers["host"]
    assert (await client.send(request)).status_code == 400


@pytest.mark.parametrize("method", ["POST", "PATCH", "PUT", "DELETE"])
@pytest.mark.parametrize("origin_headers", [
    [],
    [("origin", "https://example.org")],
    [("origin", "null")],
    [("origin", UI_ORIGIN), ("origin", UI_ORIGIN)],
])
async def test_write_requires_exactly_one_allowed_origin(client, method, origin_headers):
    response = await client.request(
        method, "/health", headers=[*origin_headers, ("x-forwarded-host", "127.0.0.1:5173")]
    )
    assert response.status_code == 403
    assert response.json()["code"] == "origin_forbidden"
    assert response.json()["details"] == []


async def test_allowed_origin_passes_to_router_and_preserves_allow(client):
    response = await client.post("/health", headers={"origin": UI_ORIGIN})
    assert response.status_code == 405
    assert response.headers["allow"] == "GET"
    assert response.json()["code"] == "method_not_allowed"


@pytest.mark.parametrize("method,status", [("GET", 200), ("OPTIONS", 405)])
async def test_cross_origin_requests_get_no_cors_permission(client, method, status):
    response = await client.request(
        method, "/health", headers={
            "origin": "https://example.org",
            "access-control-request-method": "POST",
        }
    )
    assert response.status_code == status
    assert not any(name.startswith("access-control-allow-") for name in response.headers)


async def test_validation_error_reports_path_without_raw_value():
    app = create_app()

    @app.get("/test-validation")
    def validation_route(count: int):
        return count

    async with http_client(app) as client:
        response = await client.get("/test-validation", params={"count": "private data"})
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert response.json()["details"] == [{
        "path": "/query/count",
        "code": "invalid_format",
        "message": "This request field is invalid.",
    }]
    assert "private data" not in response.text


async def test_unexpected_error_is_sanitized():
    app = create_app()

    @app.get("/test-failure")
    def failing_route():
        raise RuntimeError("private diagnostic")

    async with http_client(app, raise_app_exceptions=False) as client:
        response = await client.get("/test-failure")
    assert response.status_code == 500
    assert response.json() == {
        "code": "internal_error",
        "message": "An unexpected error occurred.",
        "details": [],
    }

async def test_server_owns_request_ids(client):
    supplied = "00000000-0000-4000-8000-000000000001"
    responses = [
        await client.get("/health", headers={"X-Request-ID": supplied}),
        await client.post("/health", headers={"X-Request-ID": supplied}),
        await client.get("/health", headers={"Host": "example.invalid", "X-Request-ID": supplied}),
    ]
    assert [item.status_code for item in responses] == [200, 403, 400]
    ids = [item.headers.get_list("x-request-id") for item in responses]
    assert all(len(values) == 1 and UUID(values[0]).version == 4 for values in ids)
    assert len({values[0] for values in ids}) == len(ids)
    assert all(supplied not in values for values in ids)


async def test_concurrent_requests_keep_diagnostic_context(caplog):
    app = create_app()
    barrier = asyncio.Barrier(8)

    @app.get("/probe-ok/{item}")
    async def success(item: str):
        await barrier.wait()
        return {"status": "ok"}

    @app.get("/probe-fail/{item}")
    async def fail(item: str):
        await barrier.wait()
        raise RuntimeError("concurrent_exception_marker")

    caplog.set_level("INFO", logger="taskflow.http")
    async with http_client(app) as client:
        requests = [
            client.get(f"/probe-{kind}/concurrent_path_marker{i}?q=concurrent_query_marker")
            for i in range(4)
            for kind in ("ok", "fail")
        ]
        responses = await asyncio.wait_for(asyncio.gather(*requests), timeout=5)

    ids = {response.headers["x-request-id"] for response in responses}
    assert len(ids) == 8
    for index, response in enumerate(responses):
        request_id = response.headers["x-request-id"]
        records = [
            record.getMessage() for record in caplog.records
            if f"request_id={request_id} " in record.getMessage()
        ]
        if index % 2:
            assert response.status_code == 500
            context = "method=GET route=/probe-fail/{item} status_sent=500"
            assert records == [
                f"HTTP error request_id={request_id} {context} code=internal_error",
                f"HTTP request_id={request_id} {context} outcome=failed code=internal_error",
            ]
        else:
            assert response.status_code == 200
            assert records == [
                f"HTTP request_id={request_id} method=GET route=/probe-ok/{{item}} "
                "status_sent=200 outcome=complete code=-",
            ]

    assert "concurrent_" not in caplog.text

