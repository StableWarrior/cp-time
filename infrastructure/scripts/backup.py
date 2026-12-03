"""Create a custom-format dump with restrictive permissions and a SHA256 sidecar."""

import os
from datetime import datetime, timezone
from uuid import uuid4

from db_tools import ROOT, database_name, db_tool, sha256_file


def backup():
    directory = ROOT / "backups"
    directory.mkdir(mode=0o700, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = directory / f"cp-time-{stamp}-{uuid4().hex[:8]}.dump"
    temporary = target.with_suffix(".partial")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as output:
            db_tool("pg_dump", "-d", database_name(), "-Fc", "--no-owner", stdout=output)
        with temporary.open("rb") as stream:
            db_tool("pg_restore", "--list", stdin=stream, capture_output=True)
        temporary.rename(target)
    finally:
        temporary.unlink(missing_ok=True)
    digest = sha256_file(target)
    sidecar = target.with_suffix(".dump.sha256")
    with os.fdopen(os.open(sidecar, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as output:
        output.write(f"{digest}  {target.name}\n")
    return target


if __name__ == "__main__":
    print(backup())
