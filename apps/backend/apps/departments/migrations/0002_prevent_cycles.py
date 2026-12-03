from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("departments", "0001_initial")]
    operations = [migrations.RunSQL(
        """
        CREATE FUNCTION cp_time_department_acyclic() RETURNS trigger AS $$
        BEGIN
          PERFORM pg_advisory_xact_lock(hashtext('cp-time:department-tree'));
          IF NEW.parent_id IS NOT NULL AND EXISTS (
            WITH RECURSIVE ancestors(id, parent_id) AS (
              SELECT id, parent_id FROM departments_department WHERE id = NEW.parent_id
              UNION
              SELECT d.id, d.parent_id FROM departments_department d JOIN ancestors a ON d.id = a.parent_id
            ) SELECT 1 FROM ancestors WHERE id = NEW.id
          ) THEN
            RAISE EXCEPTION 'Department cycle' USING ERRCODE = '23514';
          END IF;
          RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        CREATE TRIGGER cp_time_department_no_cycles BEFORE INSERT OR UPDATE OF parent_id
        ON departments_department FOR EACH ROW EXECUTE FUNCTION cp_time_department_acyclic();
        """,
        "DROP TRIGGER cp_time_department_no_cycles ON departments_department; DROP FUNCTION cp_time_department_acyclic();",
    )]
