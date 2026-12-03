from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("timesheets", "0004_workflow_guards")]
    operations = [migrations.RunSQL(
        """
        CREATE FUNCTION cp_approval_person_identity() RETURNS trigger AS $$
        BEGIN
          IF NEW.decision='APPROVED' AND EXISTS (
            SELECT 1 FROM timesheets_timesheet t
            JOIN employees_employee e ON e.id=t.employee_id
            JOIN employees_employee own ON own.person_id=e.person_id AND own.user_id=NEW.actor_id
            WHERE t.id=NEW.timesheet_id
          ) THEN
            RAISE EXCEPTION 'Cannot approve own natural person' USING ERRCODE = '23514';
          END IF;
          RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        CREATE TRIGGER cp_approval_person_check BEFORE INSERT ON approvals_timesheetapproval
        FOR EACH ROW EXECUTE FUNCTION cp_approval_person_identity();
        """,
        """
        DROP TRIGGER cp_approval_person_check ON approvals_timesheetapproval;
        DROP FUNCTION cp_approval_person_identity();
        """,
    )]
