"""Add deadline precision, reversible deletes, reminders and preferences."""

from alembic import op
from alembic.util import CommandError
import sqlalchemy as sa

revision = "0002_taskflow_scheduling"
down_revision = "0001_taskflow_base"
branch_labels = None
depends_on = None


def runtime_role() -> str:
    database = op.get_bind().scalar(sa.text("SELECT current_database()"))
    return {"taskflow": "taskflow_app", "taskflow_test": "taskflow_test_app"}[database]


def upgrade() -> None:
    op.add_column("tasks", sa.Column("due_time", sa.Time()))
    op.add_column("tasks", sa.Column("due_time_zone", sa.Text()))
    op.add_column("tasks", sa.Column("due_at", sa.DateTime(timezone=True)))
    op.add_column("tasks", sa.Column("deleted_at", sa.DateTime(timezone=True)))
    op.add_column("tasks", sa.Column("undo_expires_at", sa.DateTime(timezone=True)))
    op.add_column("tasks", sa.Column("deletion_id", sa.Uuid()))
    op.add_column("tasks", sa.Column("last_restored_deletion_id", sa.Uuid()))
    op.create_check_constraint(
        "ck_tasks_deadline_shape", "tasks",
        "(due_time IS NULL AND due_time_zone IS NULL AND due_at IS NULL) OR "
        "(due_date IS NOT NULL AND due_time IS NOT NULL AND due_time_zone IS NOT NULL "
        "AND due_at IS NOT NULL AND due_time_zone <> '' AND due_time < TIME '24:00:00')",
    )
    op.create_check_constraint(
        "ck_tasks_tombstone", "tasks",
        "(deleted_at IS NULL AND undo_expires_at IS NULL AND deletion_id IS NULL) OR "
        "(deleted_at IS NOT NULL AND undo_expires_at IS NOT NULL AND deletion_id IS NOT NULL "
        "AND undo_expires_at = deleted_at + INTERVAL '30 seconds' "
        "AND last_restored_deletion_id IS NULL)",
    )
    op.create_index("ix_tasks_due_date", "tasks", ["due_date"])

    op.create_table(
        "local_settings",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("display_time_zone", sa.Text(), server_default="Asia/Riyadh", nullable=False),
        sa.CheckConstraint("id = 1", name="ck_local_settings_singleton"),
    )
    op.execute("INSERT INTO public.local_settings (id) VALUES (1)")

    op.create_table(
        "reminder_claim_receipts",
        sa.Column("claim_id", sa.Uuid(), primary_key=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_reminder_claim_receipts_expires_at", "reminder_claim_receipts", ["expires_at"])

    op.create_table(
        "reminder_configurations",
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("offset_minutes", sa.Integer()),
        sa.Column("explicit_date", sa.Date()),
        sa.Column("explicit_time", sa.Time()),
        sa.Column("explicit_time_zone", sa.Text()),
        sa.Column("explicit_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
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
        sa.CheckConstraint("generation > 0", name="ck_reminder_config_generation"),
    )

    op.create_table(
        "reminder_occurrences",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.Text(), server_default="pending", nullable=False),
        sa.Column("claim_id", sa.Uuid()),
        sa.Column("claimed_at", sa.DateTime(timezone=True)),
        sa.Column("parent_occurrence_id", sa.Uuid()),
        sa.CheckConstraint("generation > 0", name="ck_reminder_occurrences_generation"),
        sa.CheckConstraint("parent_occurrence_id <> id", name="ck_reminder_occurrences_parent"),
        sa.CheckConstraint(
            "(state = 'claimed' AND claim_id IS NOT NULL AND claimed_at IS NOT NULL) OR "
            "(state IN ('pending', 'missed', 'cancelled') AND claim_id IS NULL AND claimed_at IS NULL)",
            name="ck_reminder_occurrences_state_claim",
        ),
        sa.UniqueConstraint("parent_occurrence_id", name="uq_reminder_occurrences_parent"),
        sa.UniqueConstraint("id", "task_id", "generation", name="uq_reminder_occurrences_parent_scope"),
        sa.ForeignKeyConstraint(
            ["parent_occurrence_id", "task_id", "generation"],
            ["reminder_occurrences.id", "reminder_occurrences.task_id", "reminder_occurrences.generation"],
            name="fk_reminder_occurrences_parent_scope",
            ondelete="CASCADE",
        ),
    )
    op.create_index(
        "ix_reminder_occurrences_pending_at", "reminder_occurrences", ["scheduled_at", "id"],
        postgresql_where=sa.text("state = 'pending'"),
    )
    op.create_index(
        "uq_reminder_occurrences_primary", "reminder_occurrences", ["task_id", "generation"],
        unique=True, postgresql_where=sa.text("parent_occurrence_id IS NULL"),
    )

    role = runtime_role()
    op.execute(f"GRANT USAGE ON SCHEMA public TO {role}")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON public.tasks, public.task_create_requests, "
        "public.reminder_configurations, public.reminder_occurrences, "
        f"public.reminder_claim_receipts TO {role}"
    )
    op.execute(f"GRANT SELECT, UPDATE (display_time_zone) ON public.local_settings TO {role}")


def downtime_guard() -> None:
    connection = op.get_bind()
    connection.exec_driver_sql("""
        LOCK TABLE public.tasks, public.reminder_configurations, public.reminder_occurrences,
                   public.reminder_claim_receipts, public.local_settings IN ACCESS EXCLUSIVE MODE
    """)
    unsafe = connection.scalar(sa.text("""
        SELECT EXISTS (SELECT 1 FROM public.tasks
                       WHERE due_time IS NOT NULL OR due_time_zone IS NOT NULL OR due_at IS NOT NULL
                          OR deleted_at IS NOT NULL OR undo_expires_at IS NOT NULL OR deletion_id IS NOT NULL
                          OR last_restored_deletion_id IS NOT NULL)
            OR EXISTS (SELECT 1 FROM public.reminder_configurations)
            OR EXISTS (SELECT 1 FROM public.reminder_occurrences)
            OR EXISTS (SELECT 1 FROM public.reminder_claim_receipts)
            OR NOT EXISTS (SELECT 1 FROM public.local_settings WHERE id=1 AND display_time_zone='Asia/Riyadh')
    """))
    if unsafe:
        raise CommandError("unsafe_downgrade: scheduling, deletion, reminder or preference data would be lost")


def downgrade() -> None:
    downtime_guard()
    role = runtime_role()
    op.execute(f"REVOKE SELECT, INSERT, UPDATE, DELETE ON public.tasks, public.task_create_requests FROM {role}")
    op.drop_table("reminder_occurrences")
    op.drop_table("reminder_configurations")
    op.drop_table("reminder_claim_receipts")
    op.drop_table("local_settings")
    op.drop_index("ix_tasks_due_date", table_name="tasks")
    op.drop_constraint("ck_tasks_tombstone", "tasks", type_="check")
    op.drop_constraint("ck_tasks_deadline_shape", "tasks", type_="check")
    for column in (
        "last_restored_deletion_id", "deletion_id", "undo_expires_at", "deleted_at",
        "due_at", "due_time_zone", "due_time",
    ):
        op.drop_column("tasks", column)
