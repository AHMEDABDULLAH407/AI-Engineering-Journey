"""Local HTTP policy and diagnostics for the full ASGI response lifecycle."""

import asyncio
import logging
from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import Settings
from app.errors import ERRORS, error_response

WRITE_METHODS = {"POST", "PATCH", "PUT", "DELETE"}
KNOWN_METHODS = WRITE_METHODS | {"GET", "HEAD", "OPTIONS", "TRACE", "CONNECT"}
logger = logging.getLogger("taskflow.http")


class LocalHTTPMiddleware:
    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = str(uuid4())
        method = scope["method"]
        log_method = method if method in KNOWN_METHODS else "<other>"
        start_attempted = False
        status_sent = None
        failure = None

        async def track_response(message: Message) -> None:
            nonlocal start_attempted, status_sent
            if message["type"] != "http.response.start":
                await send(message)
                return

            MutableHeaders(scope=message)["X-Request-ID"] = request_id
            # The transport may fail after writing some headers. A second
            # response is unsafe once the start message has reached send.
            start_attempted = True
            await send(message)
            status_sent = message["status"]

        try:
            headers = Headers(scope=scope)
            if headers.getlist("host") != [self.settings.api_host]:
                await error_response(400)(scope, receive, track_response)
            elif method in WRITE_METHODS and headers.getlist("origin") != [
                self.settings.ui_origin
            ]:
                await error_response(403)(scope, receive, track_response)
            else:
                await self.app(scope, receive, track_response)
        except asyncio.CancelledError:
            failure = "request_cancelled"
            raise
        except Exception:
            if start_attempted:
                failure = (
                    "response_failed_after_start"
                    if status_sent is not None
                    else "response_start_failed"
                )
                # Uvicorn closes an unfinished response when the ASGI app
                # returns. The exception stays within this request boundary.
            else:
                failure = "internal_error"
                try:
                    await error_response(500)(scope, receive, track_response)
                except Exception:
                    failure = "error_response_delivery_failed"
        finally:
            route = getattr(scope.get("route"), "path", "<unmatched>")
            if failure:
                logger.error(
                    "HTTP error request_id=%s method=%s route=%s status_sent=%s code=%s",
                    request_id, log_method, route, status_sent, failure,
                )

            if failure:
                code = failure
            elif status_sent is not None and status_sent >= 400:
                code = scope.get("taskflow_error_code") or ERRORS.get(status_sent, ("http_error", ""))[0]
            else:
                code = "-"
            failed = failure is not None or (status_sent is not None and status_sent >= 500)
            logger.log(
                logging.ERROR if failed else logging.INFO,
                "HTTP request_id=%s method=%s route=%s status_sent=%s outcome=%s code=%s",
                request_id, log_method, route, status_sent,
                "failed" if failed else "complete", code,
            )
