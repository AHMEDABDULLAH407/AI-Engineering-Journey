"""Validate persisted calendar and time-zone inputs at the PostgreSQL boundary."""

from alembic import op

revision = "0003_taskflow_time_integrity"
down_revision = "0002_taskflow_scheduling"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("LOCK TABLE public.tasks, public.reminder_configurations, public.local_settings IN SHARE ROW EXCLUSIVE MODE")
    op.execute("""
        CREATE FUNCTION public.taskflow_require_iana_zone(zone_name text, rule_name text)
        RETURNS void LANGUAGE plpgsql AS $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_timezone_names WHERE name = zone_name) THEN
                RAISE EXCEPTION USING ERRCODE = '23514', CONSTRAINT = rule_name,
                    MESSAGE = 'Invalid IANA time zone';
            END IF;
        END
        $$
    """)
    op.execute("""
        CREATE FUNCTION public.taskflow_require_wall_time(
            local_day date, wall_time time, zone_name text, instant timestamptz, rule_name text
        ) RETURNS void LANGUAGE plpgsql AS $$
        BEGIN
            IF local_day IS NOT NULL AND local_day NOT BETWEEN DATE '0001-01-01' AND DATE '9999-12-31' THEN
                RAISE EXCEPTION USING ERRCODE = '23514', CONSTRAINT = rule_name,
                    MESSAGE = 'Calendar date is out of range';
            END IF;
            IF instant IS NULL THEN
                RETURN;
            END IF;
            PERFORM public.taskflow_require_iana_zone(zone_name, rule_name);
            IF instant < TIMESTAMPTZ '0001-01-01 00:00:00+00'
                OR instant >= TIMESTAMPTZ '10000-01-01 00:00:00+00'
                OR pg_catalog.timezone(zone_name, instant) IS DISTINCT FROM local_day + wall_time THEN
                RAISE EXCEPTION USING ERRCODE = '23514', CONSTRAINT = rule_name,
                    MESSAGE = 'Local wall time and UTC instant disagree';
            END IF;
        END
        $$
    """)
    op.execute("""
        SELECT public.taskflow_require_wall_time(due_date, due_time, due_time_zone, due_at, 'task_deadline_time')
        FROM public.tasks
    """)
    op.execute("""
        SELECT public.taskflow_require_wall_time(
            explicit_date, explicit_time, explicit_time_zone, explicit_at, 'reminder_explicit_time'
        ) FROM public.reminder_configurations
    """)
    op.execute("""
        SELECT public.taskflow_require_iana_zone(display_time_zone, 'settings_display_zone')
        FROM public.local_settings
    """)
    op.execute("""
        CREATE FUNCTION public.taskflow_validate_time_write() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_TABLE_NAME = 'tasks' THEN
                IF TG_OP = 'UPDATE' THEN
                    IF ROW(NEW.due_date, NEW.due_time, NEW.due_time_zone, NEW.due_at)
                        IS NOT DISTINCT FROM ROW(OLD.due_date, OLD.due_time, OLD.due_time_zone, OLD.due_at)
                    THEN RETURN NEW; END IF;
                END IF;
                PERFORM public.taskflow_require_wall_time(
                    NEW.due_date, NEW.due_time, NEW.due_time_zone, NEW.due_at, 'task_deadline_time'
                );
            ELSIF TG_TABLE_NAME = 'reminder_configurations' THEN
                IF TG_OP = 'UPDATE' THEN
                    IF ROW(NEW.explicit_date, NEW.explicit_time, NEW.explicit_time_zone, NEW.explicit_at)
                        IS NOT DISTINCT FROM ROW(OLD.explicit_date, OLD.explicit_time, OLD.explicit_time_zone, OLD.explicit_at)
                    THEN RETURN NEW; END IF;
                END IF;
                PERFORM public.taskflow_require_wall_time(
                    NEW.explicit_date, NEW.explicit_time, NEW.explicit_time_zone, NEW.explicit_at, 'reminder_explicit_time'
                );
            ELSE
                PERFORM public.taskflow_require_iana_zone(NEW.display_time_zone, 'settings_display_zone');
            END IF;
            RETURN NEW;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER taskflow_validate_deadline
        BEFORE INSERT OR UPDATE OF due_date, due_time, due_time_zone, due_at ON public.tasks
        FOR EACH ROW EXECUTE FUNCTION public.taskflow_validate_time_write()
    """)
    op.execute("""
        CREATE TRIGGER taskflow_validate_reminder_time
        BEFORE INSERT OR UPDATE OF explicit_date, explicit_time, explicit_time_zone, explicit_at
        ON public.reminder_configurations
        FOR EACH ROW EXECUTE FUNCTION public.taskflow_validate_time_write()
    """)
    op.execute("""
        CREATE TRIGGER taskflow_validate_display_zone
        BEFORE INSERT OR UPDATE OF display_time_zone ON public.local_settings
        FOR EACH ROW EXECUTE FUNCTION public.taskflow_validate_time_write()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER taskflow_validate_display_zone ON public.local_settings")
    op.execute("DROP TRIGGER taskflow_validate_reminder_time ON public.reminder_configurations")
    op.execute("DROP TRIGGER taskflow_validate_deadline ON public.tasks")
    op.execute("DROP FUNCTION public.taskflow_validate_time_write()")
    op.execute("DROP FUNCTION public.taskflow_require_wall_time(date, time, text, timestamptz, text)")
    op.execute("DROP FUNCTION public.taskflow_require_iana_zone(text, text)")
