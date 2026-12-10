"""Routes for the documented local v1 API."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from pydantic import BaseModel

from app import task_service as service
from app.api_validation import bounded_text, date_value, empty_body, enum, idempotency_key, invalid
from app.api_validation import json_body, keys, pagination, query_fields, task_input, time_zone, uuid_value
from app.database import transaction
from app.maintenance import cleanup_expired
from app.models import Task
from app.schemas.errors import APIError


class TaskResponse(BaseModel):
    id: str
    title: str
    priority: str
    due_date: str | None
    due_time: str | None
    due_time_zone: str | None
    due_at: str | None
    completed: bool
    completed_at: str | None
    created_at: str
    updated_at: str
    reminder: dict | None


class TaskPage(BaseModel):
    items: list[TaskResponse]
    total: int
    limit: int
    offset: int


class Occurrence(BaseModel):
    id: str
    task_id: str
    scheduled_at: str


class Reminder(Occurrence):
    state: str


class ReminderPage(BaseModel):
    items: list[Reminder]
    total: int
    limit: int
    offset: int


class ClaimResult(BaseModel):
    items: list[Occurrence]


class Preferences(BaseModel):
    display_time_zone: str


class Stats(BaseModel):
    total: int
    pending: int
    completed: int
    overdue: int
    time_zone: str


router = APIRouter(prefix="/api/v1", responses={
    status: {"model": APIError} for status in (403, 404, 409, 413, 415, 422, 503)
})
JsonBody = Annotated[dict, Depends(json_body)]
PRIORITIES = ("low", "medium", "high")
TASK_QUERY_FIELDS = ("q", "status", "priority", "due_from", "due_to", "limit", "offset")
REMINDER_QUERY_FIELDS = ("state", "limit", "offset")

STRING = {"type": "string"}
NULLABLE = {"type": ["string", "null"]}
REMINDER_SCHEMA = {"oneOf": [
    {"type": "null"},
    {"type": "object", "additionalProperties": False, "required": ["mode", "offset_minutes"],
     "properties": {"mode": {"const": "relative"},
                    "offset_minutes": {"type": "integer", "enum": [0, 5, 15, 30, 60, 1440]}}},
    {"type": "object", "additionalProperties": False, "required": ["mode", "date", "time", "time_zone"],
     "properties": {"mode": {"const": "explicit"}, "date": {"type": "string", "format": "date"},
                    "time": STRING, "time_zone": STRING, "utc_offset": STRING}},
]}
TASK_FIELDS = {
    "title": {"type": "string", "minLength": 1, "maxLength": 200},
    "priority": {"type": "string", "enum": list(PRIORITIES)},
    "due_date": {**NULLABLE, "format": "date"},
    "due_time": NULLABLE, "due_time_zone": NULLABLE, "due_utc_offset": NULLABLE, "reminder": REMINDER_SCHEMA,
}


def body_schema(properties, required=()):
    return {"requestBody": {"required": True, "content": {"application/json": {"schema": {
        "type": "object", "additionalProperties": False, "minProperties": 1,
        "properties": properties, "required": list(required),
    }}}}}


def query_schema(names):
    parameters = []
    for name in names:
        schema = STRING
        if name == "limit":
            schema = {"type": "integer", "minimum": 1, "maximum": 100, "default": 25}
        elif name == "offset":
            schema = {"type": "integer", "minimum": 0, "maximum": 2147483647, "default": 0}
        elif name in {"due_from", "due_to"}:
            schema = {"type": "string", "format": "date"}
        elif name in {"priority", "state", "status"}:
            options = {"priority": PRIORITIES, "state": ("pending", "missed"), "status": ("pending", "completed")}
            schema = {"type": "string", "enum": list(options[name])}
        parameters.append({"name": name, "in": "query", "required": False, "schema": schema})
    return {"parameters": parameters}


def session_for(request):
    return transaction(request.app.state.engine_provider())


@router.post("/tasks", status_code=201, response_model=TaskResponse, tags=["tasks"], openapi_extra={
    **body_schema({**TASK_FIELDS, "priority": {**TASK_FIELDS["priority"], "default": "medium"}}, ("title",)),
    "parameters": [{"name": "Idempotency-Key", "in": "header", "required": True,
                    "schema": {"type": "string", "format": "uuid"}}],
}, responses={201: {"headers": {"Location": {"schema": STRING}}}})
def create_task(request: Request, response: Response, payload: JsonBody, background: BackgroundTasks):
    query_fields(request, ())
    key = idempotency_key(request)
    fields = task_input(payload, create=True)
    with session_for(request) as session:
        body, location = service.create_task(session, key, fields)
    background.add_task(cleanup_expired, request.app.state.engine_provider())
    response.headers["Location"] = location
    return body


@router.get("/tasks", response_model=TaskPage, tags=["tasks"], openapi_extra=query_schema(TASK_QUERY_FIELDS))
def tasks(request: Request):
    params = query_fields(request, TASK_QUERY_FIELDS)
    limit, offset = pagination(params)
    filters = []
    if "q" in params:
        q = bounded_text(params["q"], "/query/q", 0)
        if q:
            term = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            filters.append(Task.title.ilike(f"%{term}%", escape="\\"))
    if "status" in params:
        status = enum(params["status"], "/query/status", ("pending", "completed"))
        filters.append(Task.completed_at.is_(None) if status == "pending" else Task.completed_at.is_not(None))
    if "priority" in params:
        filters.append(Task.priority == enum(params["priority"], "/query/priority", PRIORITIES))
    lower = date_value(params["due_from"], "/query/due_from") if "due_from" in params else None
    upper = date_value(params["due_to"], "/query/due_to") if "due_to" in params else None
    if lower is not None and upper is not None and lower > upper:
        invalid("/query/due_to", "invalid_range")
    if lower is not None:
        filters.append(Task.due_date >= lower)
    if upper is not None:
        filters.append(Task.due_date <= upper)
    with session_for(request) as session:
        return service.list_tasks(session, filters, limit, offset)


@router.get("/tasks/{task_id}", response_model=TaskResponse, tags=["tasks"])
def get_task(request: Request, task_id: str):
    query_fields(request, ())
    task = uuid_value(task_id, "/path/task_id")
    with session_for(request) as session:
        return service.read_task(session, task)


@router.patch("/tasks/{task_id}", response_model=TaskResponse, tags=["tasks"],
              openapi_extra=body_schema(TASK_FIELDS))
def edit_task(request: Request, task_id: str, payload: JsonBody):
    query_fields(request, ())
    task = uuid_value(task_id, "/path/task_id")
    fields = task_input(payload)
    with session_for(request) as session:
        return service.edit_task(session, task, fields)


@router.put("/tasks/{task_id}/completion", response_model=TaskResponse, tags=["tasks"],
            dependencies=[Depends(empty_body)])
def complete_task(request: Request, task_id: str):
    query_fields(request, ())
    task = uuid_value(task_id, "/path/task_id")
    with session_for(request) as session:
        return service.complete_task(session, task)


@router.delete("/tasks/{task_id}", status_code=204, tags=["tasks"], dependencies=[Depends(empty_body)],
               responses={204: {"headers": {"Undo-Token": {"schema": {"type": "string", "format": "uuid"}},
                                            "Undo-Until": {"schema": {"type": "string", "format": "date-time"}}}}})
def delete_task(request: Request, task_id: str):
    query_fields(request, ())
    task = uuid_value(task_id, "/path/task_id")
    with session_for(request) as session:
        token, expires = service.delete_task(session, task)
    return Response(status_code=204, headers={"Undo-Token": token, "Undo-Until": expires})


@router.put("/tasks/{task_id}/restoration", response_model=TaskResponse, tags=["tasks"],
            openapi_extra=body_schema({"deletion_id": {"type": "string", "format": "uuid"}}, ("deletion_id",)))
def restore_task(request: Request, task_id: str, payload: JsonBody):
    query_fields(request, ())
    task = uuid_value(task_id, "/path/task_id")
    keys(payload, {"deletion_id"}, {"deletion_id"})
    token = uuid_value(payload["deletion_id"], "/body/deletion_id")
    with session_for(request) as session:
        return service.restore_task(session, task, token)


@router.get("/stats", response_model=Stats, tags=["statistics"])
def read_stats(request: Request):
    query_fields(request, ())
    with session_for(request) as session:
        return service.stats(session)


@router.get("/preferences", response_model=Preferences, tags=["preferences"])
def read_preferences(request: Request):
    query_fields(request, ())
    with session_for(request) as session:
        return service.preference(session)


@router.patch("/preferences", response_model=Preferences, tags=["preferences"],
              openapi_extra=body_schema({"display_time_zone": STRING}, ("display_time_zone",)))
def change_preferences(request: Request, payload: JsonBody):
    query_fields(request, ())
    keys(payload, {"display_time_zone"}, {"display_time_zone"})
    zone = time_zone(payload["display_time_zone"], "/body/display_time_zone")
    with session_for(request) as session:
        return service.preference(session, zone)


@router.get("/reminders", response_model=ReminderPage, tags=["reminders"],
            openapi_extra=query_schema(REMINDER_QUERY_FIELDS))
def reminders(request: Request):
    params = query_fields(request, REMINDER_QUERY_FIELDS)
    state = enum(params["state"], "/query/state", ("pending", "missed")) if "state" in params else None
    limit, offset = pagination(params)
    with session_for(request) as session:
        return service.list_reminders(session, state, limit, offset)


@router.post("/reminders/claim", response_model=ClaimResult, tags=["reminders"],
             openapi_extra=body_schema({"claim_id": {"type": "string", "format": "uuid"}}, ("claim_id",)))
def claim_reminders(request: Request, payload: JsonBody):
    query_fields(request, ())
    keys(payload, {"claim_id"}, {"claim_id"})
    claim = uuid_value(payload["claim_id"], "/body/claim_id", canonical_v4=True)
    with session_for(request) as session:
        return service.claim_reminders(session, claim)


@router.put("/reminders/{occurrence_id}/snooze", response_model=Reminder, tags=["reminders"],
            dependencies=[Depends(empty_body)])
def snooze_reminder(request: Request, occurrence_id: str):
    query_fields(request, ())
    occurrence = uuid_value(occurrence_id, "/path/occurrence_id")
    with session_for(request) as session:
        return service.snooze(session, occurrence)
