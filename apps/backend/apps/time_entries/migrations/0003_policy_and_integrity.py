from django.db import migrations


def seed_policy(apps, schema_editor):
    apps.get_model("time_entries", "TimeEntryPolicy").objects.get_or_create(pk=1)


class Migration(migrations.Migration):
    dependencies = [("time_entries", "0002_initial")]
    operations = [
        migrations.RunPython(seed_policy, migrations.RunPython.noop),
        migrations.RunSQL(
            """
            CREATE FUNCTION cp_time_entry_links() RETURNS trigger AS $$
            BEGIN
              IF NOT EXISTS (
                SELECT 1 FROM time_entries_employeeday d
                JOIN timesheets_timesheet t ON t.id = NEW.timesheet_id AND t.employee_id = d.employee_id
                JOIN timesheets_reportingperiod p ON p.id = t.period_id
                JOIN employees_employeeassignmenthistory a ON a.id = NEW.assignment_id AND a.employee_id = d.employee_id
                WHERE d.id = NEW.day_id AND date_trunc('month', d.work_date)::date = p.month
                  AND a.valid_from <= d.work_date AND (a.valid_to IS NULL OR d.work_date < a.valid_to)
              ) THEN
                RAISE EXCEPTION 'Time entry links are inconsistent' USING ERRCODE = '23514';
              END IF;
              RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
            CREATE TRIGGER cp_time_entry_consistent BEFORE INSERT OR UPDATE ON time_entries_timeentry
            FOR EACH ROW EXECUTE FUNCTION cp_time_entry_links();

            CREATE FUNCTION cp_time_entry_history_immutable() RETURNS trigger AS $$
            BEGIN
              RAISE EXCEPTION 'Time entry history is immutable' USING ERRCODE = '23514';
            END;
            $$ LANGUAGE plpgsql;
            CREATE TRIGGER cp_time_revision_immutable BEFORE UPDATE OR DELETE ON time_entries_timeentryrevision
            FOR EACH ROW EXECUTE FUNCTION cp_time_entry_history_immutable();
            CREATE TRIGGER cp_time_idempotency_immutable BEFORE UPDATE OR DELETE ON time_entries_idempotencyrequest
            FOR EACH ROW EXECUTE FUNCTION cp_time_entry_history_immutable();
            """,
            """
            DROP TRIGGER cp_time_idempotency_immutable ON time_entries_idempotencyrequest;
            DROP TRIGGER cp_time_revision_immutable ON time_entries_timeentryrevision;
            DROP FUNCTION cp_time_entry_history_immutable();
            DROP TRIGGER cp_time_entry_consistent ON time_entries_timeentry;
            DROP FUNCTION cp_time_entry_links();
            """,
        ),
    ]
