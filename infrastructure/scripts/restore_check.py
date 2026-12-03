"""Restore into a newly created isolated database. Never restore over the source."""

import argparse
from pathlib import Path
from uuid import uuid4

from backup import backup
from db_tools import database_name, db_tool, inventory, print_result, sha256_file


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dump", type=Path, help="Existing dump with .sha256 sidecar")
    args = parser.parse_args()
    source = database_name()
    before = inventory(source)
    dump = args.dump.resolve() if args.dump else backup()
    expected = dump.with_suffix(".dump.sha256").read_text().split()[0]
    actual = sha256_file(dump)
    if expected != actual:
        raise SystemExit("Backup checksum mismatch; no database changes made")
    target = f"cp_time_restore_check_{uuid4().hex}"
    db_tool("createdb", "--maintenance-db", source, target)
    try:
        with dump.open("rb") as stream:
            db_tool(
                "pg_restore",
                "--dbname",
                target,
                "--exit-on-error",
                "--no-owner",
                "--no-privileges",
                stdin=stream,
            )
        restored = inventory(target)
        if not restored or "django_migrations" not in restored:
            raise SystemExit("Restored database has no expected application schema")
        # Comparing to the live source is valid for a fresh dump in a quiescent dev DB.
        if not args.dump and (before != restored or inventory(source) != before):
            raise SystemExit(
                "Counts differ or source changed during check; inspect before retrying"
            )
        print_result(
            {"restore": "ok", "compared_to_current_source": not args.dump, "tables": restored}
        )
    finally:
        # Only the random database created by this invocation is removed.
        db_tool("dropdb", "--maintenance-db", source, target)


if __name__ == "__main__":
    main()
