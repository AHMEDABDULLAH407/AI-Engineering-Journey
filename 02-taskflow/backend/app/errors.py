from typing import Mapping

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from app.schemas.errors import APIError, ErrorDetail

ERRORS = {
    400: ("invalid_host", "The request host is not allowed."),
    403: ("origin_forbidden", "The request origin is not allowed."),
    404: ("route_not_found", "The route was not found."),
    405: ("method_not_allowed", "The method is not allowed for this route."),
    413: ("payload_too_large", "The request body is too large."),
    415: ("unsupported_media_type", "The request media type is not supported."),
    422: ("validation_error", "The request contains invalid input."),
    500: ("internal_error", "An unexpected error occurred."),
    503: ("service_unavailable", "The service is temporarily unavailable."),
}

VALIDATION_CODES = {
    "missing": "missing",
    "extra_forbidden": "unexpected_field",
    "string_type": "invalid_type",
    "int_type": "invalid_type",
    "int_parsing": "invalid_format",
    "uuid_parsing": "invalid_format",
    "string_too_short": "invalid_length",
    "string_too_long": "invalid_length",
    "json_invalid": "malformed_json",
}


def error_response(
    status_code: int,
    *,
    details: list[ErrorDetail] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    code, message = ERRORS.get(
        status_code, ("http_error", "Request failed.")
    )
    body = APIError(code=code, message=message, details=details or [])
    return JSONResponse(body.model_dump(), status_code=status_code, headers=headers)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        return error_response(exc.status_code, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        details = []
        for error in exc.errors():
            source, *segments = error.get("loc") or ("body",)
            kind = error["type"]
            if source not in {"body", "query", "path", "header"} or kind == "json_invalid":
                source, segments = "body", []
            if source == "header":
                segments = [str(segment).lower() for segment in segments]
            escaped = [
                str(segment).replace("~", "~0").replace("/", "~1")
                for segment in segments
            ]
            details.append(
                ErrorDetail(
                    path="/" + "/".join([source, *escaped]),
                    code=VALIDATION_CODES.get(kind, "invalid_value"),
                    message="This request field is invalid.",
                )
            )
        return error_response(422, details=details)

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        return error_response(500)
