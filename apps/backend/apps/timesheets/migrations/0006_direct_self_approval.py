from django.db import migrations

# Самосогласование разрешено только для прямого согласования руководителем:
# приложение помечает такую запись payload.self = true. Все остальные
# согласования проверяются по-прежнему (в том числе по физическому лицу).
WORKFLOW_LINKS = """
CREATE OR REPLACE FUNCTION cp_workflow_links() RETURNS trigger AS $$
BEGIN
  IF TG_TABLE_NAME = 'approvals_timesheetapproval' THEN
    IF NEW.timesheet_revision <> NEW.input_revision + 1 THEN
      RAISE EXCEPTION 'Invalid decision revision' USING ERRCODE = '23514';
    END IF;
    IF NEW.decision = 'APPROVED' AND EXISTS (
      SELECT 1 FROM timesheets_timesheet t JOIN employees_employee e ON e.id=t.employee_id
      WHERE t.id=NEW.timesheet_id AND (
        (e.user_id=NEW.actor_id AND %(marked)s)
        OR t.submitted_by_id=NEW.actor_id
        OR t.approver_id IS DISTINCT FROM NEW.actor_id)) THEN
      RAISE EXCEPTION 'Self approval or wrong approver' USING ERRCODE = '23514';
    END IF;
  ELSE
    IF NOT EXISTS (SELECT 1 FROM timesheets_periodclosure c JOIN timesheets_timesheet t ON t.period_id=c.period_id
      WHERE c.id=NEW.closure_id AND t.id=NEW.timesheet_id AND c.rule_version_id=NEW.rule_version_id
        AND t.revision=NEW.timesheet_revision AND t.status='CLOSED') THEN
      RAISE EXCEPTION 'Snapshot links are inconsistent' USING ERRCODE = '23514';
    END IF;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

PERSON_IDENTITY = """
CREATE OR REPLACE FUNCTION cp_approval_person_identity() RETURNS trigger AS $$
BEGIN
  IF NEW.decision='APPROVED' AND %(marked)s AND EXISTS (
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
"""

NOT_MARKED = "COALESCE(NEW.payload->>'self', 'false') <> 'true'"
ALWAYS = "TRUE"

FORWARD = (WORKFLOW_LINKS % {"marked": NOT_MARKED}) + (PERSON_IDENTITY % {"marked": NOT_MARKED})
BACKWARD = (WORKFLOW_LINKS % {"marked": ALWAYS}) + (PERSON_IDENTITY % {"marked": ALWAYS})


class Migration(migrations.Migration):
    dependencies = [("timesheets", "0005_approval_person_identity")]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
