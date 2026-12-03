from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("timesheets", "0003_alter_reportingperiod_options_and_more"),
        ("approvals", "0001_initial"),
        ("calculations", "0004_calculationsnapshot_closure_and_more"),
    ]
    operations = [migrations.RunSQL(
        """
        CREATE FUNCTION cp_workflow_immutable() RETURNS trigger AS $$
        BEGIN
          RAISE EXCEPTION 'Workflow history is immutable' USING ERRCODE = '23514';
        END;
        $$ LANGUAGE plpgsql;
        CREATE TRIGGER cp_decision_immutable BEFORE UPDATE OR DELETE ON approvals_timesheetapproval
          FOR EACH ROW EXECUTE FUNCTION cp_workflow_immutable();
        CREATE TRIGGER cp_closure_immutable BEFORE UPDATE OR DELETE ON timesheets_periodclosure
          FOR EACH ROW EXECUTE FUNCTION cp_workflow_immutable();
        CREATE TRIGGER cp_reopening_immutable BEFORE UPDATE OR DELETE ON timesheets_periodreopening
          FOR EACH ROW EXECUTE FUNCTION cp_workflow_immutable();
        CREATE TRIGGER cp_snapshot_immutable BEFORE UPDATE OR DELETE ON calculations_calculationsnapshot
          FOR EACH ROW EXECUTE FUNCTION cp_workflow_immutable();

        CREATE FUNCTION cp_time_editable() RETURNS trigger AS $$
        DECLARE sheet_id bigint;
        BEGIN
          IF TG_OP <> 'INSERT' THEN
            IF NOT EXISTS (SELECT 1 FROM timesheets_timesheet t JOIN timesheets_reportingperiod p ON p.id=t.period_id
              WHERE t.id=OLD.timesheet_id AND t.status IN ('DRAFT','RETURNED') AND p.status='OPEN') THEN
              RAISE EXCEPTION 'Old timesheet is locked' USING ERRCODE = '23514';
            END IF;
          END IF;
          IF TG_OP <> 'DELETE' THEN
            IF NOT EXISTS (SELECT 1 FROM timesheets_timesheet t JOIN timesheets_reportingperiod p ON p.id=t.period_id
              WHERE t.id=NEW.timesheet_id AND t.status IN ('DRAFT','RETURNED') AND p.status='OPEN') THEN
              RAISE EXCEPTION 'Target timesheet is locked' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
          END IF;
          RETURN OLD;
        END;
        $$ LANGUAGE plpgsql;
        CREATE TRIGGER cp_time_editability BEFORE INSERT OR UPDATE OR DELETE ON time_entries_timeentry
          FOR EACH ROW EXECUTE FUNCTION cp_time_editable();

        CREATE FUNCTION cp_workflow_links() RETURNS trigger AS $$
        BEGIN
          IF TG_TABLE_NAME = 'approvals_timesheetapproval' THEN
            IF NEW.timesheet_revision <> NEW.input_revision + 1 THEN
              RAISE EXCEPTION 'Invalid decision revision' USING ERRCODE = '23514';
            END IF;
            IF NEW.decision = 'APPROVED' AND EXISTS (
              SELECT 1 FROM timesheets_timesheet t JOIN employees_employee e ON e.id=t.employee_id
              WHERE t.id=NEW.timesheet_id AND (e.user_id=NEW.actor_id OR t.submitted_by_id=NEW.actor_id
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
        CREATE TRIGGER cp_decision_links BEFORE INSERT ON approvals_timesheetapproval
          FOR EACH ROW EXECUTE FUNCTION cp_workflow_links();
        CREATE TRIGGER cp_snapshot_links BEFORE INSERT ON calculations_calculationsnapshot
          FOR EACH ROW EXECUTE FUNCTION cp_workflow_links();

        CREATE FUNCTION cp_rule_approval_transition() RETURNS trigger AS $$
        BEGIN
          IF to_jsonb(NEW) = to_jsonb(OLD) THEN RETURN NEW; END IF;
          IF OLD.status='DRAFT' AND NEW.status='APPROVED' THEN RETURN NEW; END IF;
          IF OLD.status='APPROVED' AND NEW.status='RETIRED'
            AND NEW.approved_by_id IS NOT DISTINCT FROM OLD.approved_by_id
            AND NEW.approved_at IS NOT DISTINCT FROM OLD.approved_at THEN RETURN NEW; END IF;
          RAISE EXCEPTION 'Rule approval is immutable' USING ERRCODE = '23514';
        END;
        $$ LANGUAGE plpgsql;
        CREATE TRIGGER cp_rule_approval_guard BEFORE UPDATE ON calculations_calculationruleversion
          FOR EACH ROW EXECUTE FUNCTION cp_rule_approval_transition();
        """,
        """
        DROP TRIGGER cp_rule_approval_guard ON calculations_calculationruleversion;
        DROP FUNCTION cp_rule_approval_transition();
        DROP TRIGGER cp_snapshot_links ON calculations_calculationsnapshot;
        DROP TRIGGER cp_decision_links ON approvals_timesheetapproval;
        DROP FUNCTION cp_workflow_links();
        DROP TRIGGER cp_time_editability ON time_entries_timeentry;
        DROP FUNCTION cp_time_editable();
        DROP TRIGGER cp_snapshot_immutable ON calculations_calculationsnapshot;
        DROP TRIGGER cp_reopening_immutable ON timesheets_periodreopening;
        DROP TRIGGER cp_closure_immutable ON timesheets_periodclosure;
        DROP TRIGGER cp_decision_immutable ON approvals_timesheetapproval;
        DROP FUNCTION cp_workflow_immutable();
        """,
    )]
