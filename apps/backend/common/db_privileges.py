"""Dedicated runtime role. Migration credentials never belong to the web process."""

from django.db import connection, transaction
from psycopg import sql

APPEND_ONLY = {
    "audit_auditlog",
    "time_entries_timeentryrevision",
    "time_entries_idempotencyrequest",
    "approvals_timesheetapproval",
    "timesheets_periodclosure",
    "timesheets_periodreopening",
    "calculations_calculationsnapshot",
}
READ_ONLY = {
    "django_migrations",
    "django_content_type",
    "auth_permission",
    "auth_group",
    "auth_group_permissions",
}
RULE_TABLE = "calculations_calculationruleversion"


def grant_runtime_permissions(role):
    """Called by the migration owner after every migrate, including newly added tables."""
    name = sql.Identifier(role)
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database(), current_user")
        database, owner = cursor.fetchone()
        if role == owner:
            raise ValueError("Runtime role must differ from the migration owner")
        cursor.execute(sql.SQL("REVOKE CREATE ON SCHEMA public FROM PUBLIC"))
        cursor.execute(
            sql.SQL("REVOKE TEMP ON DATABASE {} FROM PUBLIC").format(sql.Identifier(database))
        )
        cursor.execute(
            sql.SQL("REVOKE ALL ON DATABASE {} FROM {}").format(sql.Identifier(database), name)
        )
        cursor.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(database), name)
        )
        cursor.execute(sql.SQL("REVOKE ALL ON SCHEMA public FROM {}").format(name))
        cursor.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(name))
        cursor.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(name))
        cursor.execute(sql.SQL("REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {}").format(name))
        cursor.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"
        )
        tables = [row[0] for row in cursor.fetchall()]
        for table in tables:
            permissions = (
                "SELECT"
                if table in READ_ONLY
                else "SELECT, INSERT"
                if table in APPEND_ONLY or table == RULE_TABLE
                else "SELECT, INSERT, UPDATE"
                if table == "time_entries_timeentry"
                else "SELECT, INSERT, UPDATE, DELETE"
            )
            cursor.execute(
                sql.SQL("GRANT {} ON TABLE public.{} TO {}").format(
                    sql.SQL(permissions), sql.Identifier(table), name
                )
            )
        cursor.execute(
            sql.SQL("GRANT UPDATE(status, approved_by_id, approved_at) ON public.{} TO {}").format(
                sql.Identifier(RULE_TABLE), name
            )
        )
        cursor.execute(
            sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}").format(name)
        )


@transaction.atomic
def provision_runtime_role(role, password):
    if not role or not password:
        raise ValueError("Runtime credentials are required")
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls "
            "FROM pg_roles WHERE rolname=%s",
            [role],
        )
        existing = cursor.fetchone()
        if existing and any(existing):
            raise ValueError("Refusing a privileged role as the runtime identity")
        cursor.execute(
            "SELECT 1 FROM pg_auth_members WHERE member="
            "(SELECT oid FROM pg_roles WHERE rolname=%s)",
            [role],
        )
        if cursor.fetchone():
            raise ValueError("Runtime role must not be a member of other database roles")
        if existing is None:
            cursor.execute(
                sql.SQL(
                    "CREATE ROLE {} LOGIN NOINHERIT NOSUPERUSER NOCREATEDB "
                    "NOCREATEROLE NOREPLICATION NOBYPASSRLS"
                ).format(sql.Identifier(role))
            )
        # Parameters and a transaction-local setting keep the password out of the SQL text.
        cursor.execute(
            "SELECT set_config('cp_time.runtime_password', %s, true), "
            "set_config('cp_time.runtime_role', %s, true)",
            [password, role],
        )
        cursor.execute("""DO $$ BEGIN EXECUTE format('ALTER ROLE %I PASSWORD %L',
            current_setting('cp_time.runtime_role'), current_setting('cp_time.runtime_password'));
            END $$;""")
    grant_runtime_permissions(role)


def verify_runtime_permissions():
    problems = []
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls "
            "FROM pg_roles WHERE rolname=current_user"
        )
        if any(cursor.fetchone()):
            problems.append("privileged_runtime_role")
        cursor.execute(
            "SELECT 1 FROM pg_auth_members WHERE member="
            "(SELECT oid FROM pg_roles WHERE rolname=current_user)"
        )
        if cursor.fetchone():
            problems.append("runtime_has_role_memberships")
        cursor.execute(
            "SELECT has_schema_privilege(current_user, 'public', 'CREATE'), "
            "has_database_privilege(current_user, current_database(), 'TEMP')"
        )
        if any(cursor.fetchone()):
            problems.append("runtime_can_create_objects")
        cursor.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname='public' AND tableowner=current_user"
        )
        if cursor.fetchone():
            problems.append("runtime_owns_tables")
        for table in sorted(APPEND_ONLY):
            cursor.execute(
                "SELECT has_table_privilege(current_user, %s, 'SELECT'), "
                "has_table_privilege(current_user, %s, 'INSERT'), "
                "has_table_privilege(current_user, %s, 'UPDATE,DELETE,TRUNCATE,TRIGGER')",
                [table] * 3,
            )
            read, insert, forbidden = cursor.fetchone()
            if not read or not insert or forbidden:
                problems.append(f"invalid_append_privileges:{table}")
        cursor.execute(
            "SELECT has_table_privilege(current_user, 'calculations_calculationruleversion', "
            "'DELETE,TRUNCATE'), has_column_privilege(current_user, "
            "'calculations_calculationruleversion', 'config_hash', 'UPDATE')"
        )
        if any(cursor.fetchone()):
            problems.append("runtime_can_rewrite_rules")
    return problems
