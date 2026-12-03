"""Local maintenance of this Compose project. Never connects to a host database."""

import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compose(*args, **kwargs):
    return subprocess.run(["docker", "compose", *args], cwd=ROOT, check=True, **kwargs)


def db_tool(tool, *args, **kwargs):
    # Password is supplied inside the container; neither stdout nor command argv contains it.
    return compose(
        "exec",
        "-T",
        "db",
        "sh",
        "-c",
        'export PGPASSWORD="$POSTGRES_PASSWORD"; exec "$0" -U "$POSTGRES_USER" "$@"',
        tool,
        *args,
        **kwargs,
    )


def database_name():
    return compose(
        "exec",
        "-T",
        "db",
        "sh",
        "-c",
        'printf "%s" "$POSTGRES_DB"',
        capture_output=True,
        text=True,
    ).stdout.strip()


def query(database, sql):
    return db_tool(
        "psql",
        "-d",
        database,
        "-X",
        "-A",
        "-t",
        "-v",
        "ON_ERROR_STOP=1",
        "-c",
        sql,
        capture_output=True,
        text=True,
    ).stdout.strip()


def inventory(database):
    tables = query(
        database,
        "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename",
    ).splitlines()
    result = {}
    for table in tables:
        quoted = '"' + table.replace('"', '""') + '"'
        result[table] = int(query(database, f"SELECT count(*) FROM public.{quoted}"))
    return result


def print_result(result):
    print(json.dumps(result, ensure_ascii=False, indent=2))
