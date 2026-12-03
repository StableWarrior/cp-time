from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("audit", "0001_initial")]
    operations = [migrations.RunSQL(
        """
        CREATE FUNCTION cp_time_audit_immutable() RETURNS trigger AS $$
        BEGIN
          RAISE EXCEPTION 'Audit events cannot be modified or deleted' USING ERRCODE = '23514';
        END;
        $$ LANGUAGE plpgsql;
        CREATE TRIGGER cp_time_audit_append_only BEFORE UPDATE OR DELETE ON audit_auditlog
        FOR EACH ROW EXECUTE FUNCTION cp_time_audit_immutable();
        """,
        "DROP TRIGGER cp_time_audit_append_only ON audit_auditlog; DROP FUNCTION cp_time_audit_immutable();",
    )]
