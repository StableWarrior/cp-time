from django.db import migrations


def seed_roles(apps, schema_editor):
    group = apps.get_model("auth", "Group")
    for name in ["EMPLOYEE", "MANAGER", "ACCOUNTANT", "ADMIN"]:
        group.objects.get_or_create(name=name)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0002_loginbucket_user_session_version")]
    operations = [
        migrations.RunPython(seed_roles, migrations.RunPython.noop),
        migrations.RunSQL(
            """
            CREATE FUNCTION cp_time_revoke_sessions() RETURNS trigger AS $$
            BEGIN
              IF (NEW.password, NEW.is_active, NEW.is_staff, NEW.is_superuser, NEW.username)
                 IS DISTINCT FROM
                 (OLD.password, OLD.is_active, OLD.is_staff, OLD.is_superuser, OLD.username) THEN
                NEW.session_version := GREATEST(NEW.session_version, OLD.session_version + 1);
              ELSE
                NEW.session_version := GREATEST(NEW.session_version, OLD.session_version);
              END IF;
              RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
            CREATE TRIGGER cp_time_user_session_version
            BEFORE UPDATE ON accounts_user
            FOR EACH ROW EXECUTE FUNCTION cp_time_revoke_sessions();
            """,
            """
            DROP TRIGGER cp_time_user_session_version ON accounts_user;
            DROP FUNCTION cp_time_revoke_sessions();
            """,
        ),
    ]
