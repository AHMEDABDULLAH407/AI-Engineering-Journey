"""Strict parsing of the v1 HTTP contract before database access."""

import json
import re
from datetime import date, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import Request

from app.scheduling_time import resolve_instant
from app.schemas.errors import ErrorDetail


class APIProblem(Exception):
    def __init__(self, status, code, details=None):
        self.status = status
        self.code = code
        self.details = details or []


def invalid(path, code):
    raise APIProblem(422, "validation_error", [
        ErrorDetail(path=path, code=code, message="This request field is invalid.")
    ])


def pointer(parent, field):
    try:
        field.encode("utf-8")
    except UnicodeEncodeError:
        return parent
    return parent + "/" + field.replace("~", "~0").replace("/", "~1")


def keys(data, allowed, required=(), path="/body"):
    for key in data:
        if key not in allowed:
            invalid(pointer(path, key), "unexpected_field")
    for key in required:
        if key not in data:
            invalid(pointer(path, key), "missing")


async def request_body(request: Request, *, json_required=False):
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 16 * 1024:
            raise APIProblem(413, "payload_too_large")
        raw.extend(chunk)
    if not json_required:
        if raw:
            invalid("/body", "unexpected_body")
        return
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        raise APIProblem(415, "unsupported_media_type")
    if not raw:
        invalid("/body", "empty_body")

    def object_pairs(pairs):
        output = {}
        for key, value in pairs:
            if key in output:
                invalid("/body", "duplicate_field")
            output[key] = value
        return output

    def invalid_constant(value):
        invalid("/body", "malformed_json")

    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=object_pairs, parse_constant=invalid_constant)
    except (ValueError, RecursionError):
        invalid("/body", "malformed_json")
    if not isinstance(data, dict):
        invalid("/body", "invalid_type")
    return data


async def json_body(request: Request):
    return await request_body(request, json_required=True)


async def empty_body(request: Request):
    await request_body(request)


def string(value, path):
    if value is None:
        invalid(path, "null_not_allowed")
    if not isinstance(value, str):
        invalid(path, "invalid_type")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        invalid(path, "forbidden_character")
    if "\x00" in value:
        invalid(path, "forbidden_character")
    return value


def bounded_text(value, path, minimum):
    value = string(value, path).strip()
    if not minimum <= len(value) <= 200:
        invalid(path, "invalid_length")
    return value


def enum(value, path, allowed):
    value = string(value, path)
    if value not in allowed:
        invalid(path, "invalid_value")
    return value


def date_value(value, path):
    value = string(value, path)
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        invalid(path, "invalid_format")
    try:
        return date.fromisoformat(value)
    except ValueError:
        invalid(path, "invalid_value")


def wall_time(value, path):
    value = string(value, path)
    if not re.fullmatch(r"[0-9]{2}:[0-9]{2}", value):
        invalid(path, "invalid_format")
    try:
        return time.fromisoformat(value)
    except ValueError:
        invalid(path, "invalid_value")


def time_zone(value, path):
    value = string(value, path)
    try:
        ZoneInfo(value)
    except (ValueError, ZoneInfoNotFoundError):
        invalid(path, "invalid_value")
    return value


def offset_value(value, path):
    value = string(value, path)
    if not re.fullmatch(r"[+-][0-9]{2}:[0-9]{2}", value):
        invalid(path, "invalid_format")
    hours, minutes = int(value[1:3]), int(value[4:])
    if hours >= 24 or minutes >= 60:
        invalid(path, "invalid_value")
    return timedelta(minutes=(hours * 60 + minutes) * (-1 if value[0] == "-" else 1))


def resolved(day, clock, zone, supplied_offset, time_path, offset_path):
    try:
        return resolve_instant(day, clock, zone, supplied_offset)
    except ValueError as exc:
        code = str(exc)
        invalid(offset_path if code in {"invalid_utc_offset", "ambiguous_local_time"} else time_path, code)


DEADLINE_FIELDS = ("due_date", "due_time", "due_time_zone", "due_utc_offset")


def deadline(data):
    if "due_date" not in data:
        invalid("/body/due_date", "missing")
    raw_date = data["due_date"]
    day = date_value(raw_date, "/body/due_date") if raw_date is not None else None
    clock, zone, offset = (data.get(field) for field in DEADLINE_FIELDS[1:])
    if clock is None and zone is None and offset is None:
        return {"due_date": day, "due_time": None, "due_time_zone": None, "due_at": None}
    if day is None:
        invalid("/body/due_date", "invalid_value")
    clock = wall_time(clock, "/body/due_time")
    zone = time_zone(zone, "/body/due_time_zone")
    offset = offset_value(offset, "/body/due_utc_offset") if offset is not None else None
    instant = resolved(day, clock, zone, offset, "/body/due_time", "/body/due_utc_offset")
    return {"due_date": day, "due_time": clock, "due_time_zone": zone, "due_at": instant}


def reminder(value):
    if value is None:
        return None
    root = "/body/reminder"
    if not isinstance(value, dict):
        invalid(root, "invalid_type")
    if "mode" not in value:
        invalid(root + "/mode", "missing")
    mode = enum(value["mode"], root + "/mode", {"relative", "explicit"})
    if mode == "relative":
        keys(value, {"mode", "offset_minutes"}, {"offset_minutes"}, root)
        offset = value["offset_minutes"]
        if type(offset) is not int:
            invalid(root + "/offset_minutes", "invalid_type")
        if offset not in {0, 5, 15, 30, 60, 1440}:
            invalid(root + "/offset_minutes", "invalid_value")
        return {"mode": mode, "offset_minutes": offset}
    keys(value, {"mode", "date", "time", "time_zone", "utc_offset"}, ("date", "time", "time_zone"), root)
    day = date_value(value["date"], root + "/date")
    clock = wall_time(value["time"], root + "/time")
    zone = time_zone(value["time_zone"], root + "/time_zone")
    offset = offset_value(value["utc_offset"], root + "/utc_offset") if "utc_offset" in value else None
    instant = resolved(day, clock, zone, offset, root + "/time", root + "/utc_offset")
    return {"mode": mode, "explicit_date": day, "explicit_time": clock,
            "explicit_time_zone": zone, "explicit_at": instant}


def task_input(data, *, create=False):
    keys(data, {"title", "priority", "reminder", *DEADLINE_FIELDS}, ("title",) if create else ())
    if not data:
        invalid("/body", "empty_object")
    fields = {}
    if "title" in data:
        fields["title"] = bounded_text(data["title"], "/body/title", 1)
    if "priority" in data or create:
        fields["priority"] = enum(data.get("priority", "medium"), "/body/priority", {"low", "medium", "high"})
    if any(field in data for field in DEADLINE_FIELDS):
        fields.update(deadline(data))
    elif create:
        fields.update(deadline({"due_date": None}))
    if "reminder" in data or create:
        fields["reminder"] = reminder(data.get("reminder"))
    return fields


def uuid_value(value, path, *, canonical_v4=False):
    value = string(value, path)
    try:
        result = UUID(value)
    except ValueError:
        invalid(path, "invalid_format")
    if canonical_v4 and (str(result) != value or result.version != 4):
        invalid(path, "invalid_format")
    return result


def idempotency_key(request):
    values = request.headers.getlist("idempotency-key")
    if len(values) != 1:
        invalid("/header/idempotency-key", "duplicate_field" if values else "missing")
    return uuid_value(values[0], "/header/idempotency-key", canonical_v4=True)


def query_fields(request, allowed):
    fields = {}
    for key, value in request.query_params.multi_items():
        if key not in allowed:
            invalid(pointer("/query", key), "unexpected_field")
        if key in fields:
            invalid(pointer("/query", key), "duplicate_field")
        fields[key] = value
    return fields


def pagination(fields):
    def parse(name, default, low, high):
        value = fields.get(name, str(default))
        path = "/query/" + name
        if not re.fullmatch(r"[0-9]+", value):
            invalid(path, "invalid_format")
        value = value.lstrip("0") or "0"
        if len(value) > 10 or not low <= int(value) <= high:
            invalid(path, "invalid_range")
        return int(value)

    return parse("limit", 25, 1, 100), parse("offset", 0, 0, 2147483647)
