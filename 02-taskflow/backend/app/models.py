"""SQLAlchemy mappings for the local TaskFlow PostgreSQL schema."""

from datetime import date, datetime, time
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import (
    CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint, Index,
    Integer, LargeBinary, String, Text, Time, UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, validates


class Base(DeclarativeBase):
    pass


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint("priority IN ('low', 'medium', 'high')", name="ck_tasks_priority"),
        CheckConstraint("title ~ '[^[:space:]]'", name="ck_tasks_title_nonblank"),
        CheckConstraint(
            "(due_time IS NULL AND due_time_zone IS NULL AND due_at IS NULL) OR "
            "(due_date IS NOT NULL AND due_time IS NOT NULL AND due_time_zone IS NOT NULL "
            "AND due_at IS NOT NULL AND due_time_zone <> '' AND due_time < TIME '24:00:00')",
            name="ck_tasks_deadline_shape",
        ),
        CheckConstraint(
            "(deleted_at IS NULL AND undo_expires_at IS NULL AND deletion_id IS NULL) OR "
            "(deleted_at IS NOT NULL AND undo_expires_at IS NOT NULL AND deletion_id IS NOT NULL "
            "AND undo_expires_at = deleted_at + INTERVAL '30 seconds' "
            "AND last_restored_deletion_id IS NULL)",
            name="ck_tasks_tombstone",
        ),
        Index("ix_tasks_created_at_id", "created_at", "id"),
        Index("ix_tasks_due_date", "due_date"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    title: Mapped[str] = mapped_column(String(200))
    priority: Mapped[str] = mapped_column(String(6), server_default="medium")
    due_date: Mapped[date | None] = mapped_column(Date)
    due_time: Mapped[time | None] = mapped_column(Time)
    due_time_zone: Mapped[str | None] = mapped_column(Text)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    undo_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deletion_id: Mapped[UUID | None]
    last_restored_deletion_id: Mapped[UUID | None]


class TaskCreateRequest(Base):
    __tablename__ = "task_create_requests"
    __table_args__ = (
        CheckConstraint("octet_length(request_hash) = 32", name="ck_task_create_requests_hash"),
        Index("ix_task_create_requests_expires_at", "expires_at"),
    )

    idempotency_key: Mapped[UUID] = mapped_column(primary_key=True)
    request_hash: Mapped[bytes] = mapped_column(LargeBinary)
    response_body: Mapped[dict] = mapped_column(JSONB)
    location: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LocalSettings(Base):
    __tablename__ = "local_settings"
    __table_args__ = (CheckConstraint("id = 1", name="ck_local_settings_singleton"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    display_time_zone: Mapped[str] = mapped_column(Text, server_default="Asia/Riyadh")

    @validates("display_time_zone")
    def validate_display_zone(self, key: str, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError):
            raise ValueError("Invalid IANA display zone") from None
        return value


class ReminderConfig(Base):
    __tablename__ = "reminder_configurations"
    __table_args__ = (
        CheckConstraint(
            "(mode = 'relative' AND offset_minutes IS NOT NULL "
            "AND offset_minutes IN (0, 5, 15, 30, 60, 1440) "
            "AND explicit_date IS NULL AND explicit_time IS NULL "
            "AND explicit_time_zone IS NULL AND explicit_at IS NULL) OR "
            "(mode = 'explicit' AND offset_minutes IS NULL "
            "AND explicit_date IS NOT NULL AND explicit_time IS NOT NULL "
            "AND explicit_time_zone IS NOT NULL AND explicit_at IS NOT NULL "
            "AND explicit_time_zone <> '' AND explicit_time < TIME '24:00:00')",
            name="ck_reminder_config_schedule_shape",
        ),
        CheckConstraint("generation > 0", name="ck_reminder_config_generation"),
    )

    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True)
    generation: Mapped[int] = mapped_column(Integer)
    mode: Mapped[str] = mapped_column(Text)
    offset_minutes: Mapped[int | None]
    explicit_date: Mapped[date | None] = mapped_column(Date)
    explicit_time: Mapped[time | None] = mapped_column(Time)
    explicit_time_zone: Mapped[str | None] = mapped_column(Text)
    explicit_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReminderOccurrence(Base):
    __tablename__ = "reminder_occurrences"
    __table_args__ = (
        CheckConstraint("generation > 0", name="ck_reminder_occurrences_generation"),
        CheckConstraint(
            "(state = 'claimed' AND claim_id IS NOT NULL AND claimed_at IS NOT NULL) OR "
            "(state IN ('pending', 'missed', 'cancelled') AND claim_id IS NULL AND claimed_at IS NULL)",
            name="ck_reminder_occurrences_state_claim",
        ),
        CheckConstraint("parent_occurrence_id <> id", name="ck_reminder_occurrences_parent"),
        UniqueConstraint("parent_occurrence_id", name="uq_reminder_occurrences_parent"),
        UniqueConstraint("id", "task_id", "generation", name="uq_reminder_occurrences_parent_scope"),
        ForeignKeyConstraint(
            ["parent_occurrence_id", "task_id", "generation"],
            ["reminder_occurrences.id", "reminder_occurrences.task_id", "reminder_occurrences.generation"],
            name="fk_reminder_occurrences_parent_scope",
            ondelete="CASCADE",
        ),
        Index(
            "uq_reminder_occurrences_primary", "task_id", "generation", unique=True,
            postgresql_where=text("parent_occurrence_id IS NULL"),
        ),
        Index(
            "ix_reminder_occurrences_pending_at", "scheduled_at", "id",
            postgresql_where=text("state = 'pending'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"))
    generation: Mapped[int] = mapped_column(Integer)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(Text, server_default="pending")
    claim_id: Mapped[UUID | None]
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    parent_occurrence_id: Mapped[UUID | None]


class ReminderClaimReceipt(Base):
    __tablename__ = "reminder_claim_receipts"
    __table_args__ = (Index("ix_reminder_claim_receipts_expires_at", "expires_at"),)

    claim_id: Mapped[UUID] = mapped_column(primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
