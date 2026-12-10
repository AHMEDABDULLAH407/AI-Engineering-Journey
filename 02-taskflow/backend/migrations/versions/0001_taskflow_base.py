"""Create the base task and idempotency tables."""

from alembic import op
from alembic.util import CommandError
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001_taskflow_base"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tasks",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("priority", sa.String(6), server_default="medium", nullable=False),
        sa.Column("due_date", sa.Date()),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("priority IN ('low', 'medium', 'high')", name="ck_tasks_priority"),
        sa.CheckConstraint("title ~ '[^[:space:]]'", name="ck_tasks_title_nonblank"),
    )
    op.create_index("ix_tasks_created_at_id", "tasks", ["created_at", "id"])
    op.create_table(
        "task_create_requests",
        sa.Column("idempotency_key", sa.Uuid(), primary_key=True),
        sa.Column("request_hash", sa.LargeBinary(), nullable=False),
        sa.Column("response_body", JSONB(), nullable=False),
        sa.Column("location", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("octet_length(request_hash) = 32", name="ck_task_create_requests_hash"),
    )
    op.create_index("ix_task_create_requests_expires_at", "task_create_requests", ["expires_at"])


def downgrade() -> None:
    connection = op.get_bind()
    connection.exec_driver_sql("LOCK TABLE public.tasks, public.task_create_requests IN ACCESS EXCLUSIVE MODE")
    if connection.scalar(sa.text("""
        SELECT EXISTS (SELECT 1 FROM public.tasks)
            OR EXISTS (SELECT 1 FROM public.task_create_requests)
    """)):
        raise CommandError("unsafe_downgrade: task or create-request data would be lost")
    op.drop_table("task_create_requests")
    op.drop_table("tasks")
