"""Generate contract into temporary files and fail on drift without overwriting sources."""

import subprocess
import tempfile
from pathlib import Path

from db_tools import ROOT, compose

with tempfile.TemporaryDirectory(prefix="cp-time-contract-") as directory:
    temporary = Path(directory)
    compose(
        "exec",
        "-T",
        "backend",
        "python",
        "manage.py",
        "spectacular",
        "--validate",
        "--file",
        "/tmp/check-schema.yaml",
    )
    compose("cp", "backend:/tmp/check-schema.yaml", str(temporary / "schema.yaml"))
    subprocess.run(
        [
            "pnpm",
            "exec",
            "openapi-typescript",
            str(temporary / "schema.yaml"),
            "-o",
            str(temporary / "schema.d.ts"),
        ],
        cwd=ROOT,
        check=True,
    )
    for source, generated in [
        (ROOT / "apps/backend/schema.yaml", temporary / "schema.yaml"),
        (ROOT / "packages/api-client/src/schema.d.ts", temporary / "schema.d.ts"),
    ]:
        if source.read_bytes() != generated.read_bytes():
            raise SystemExit(f"API drift: {source.relative_to(ROOT)}; run make api-types")
print("OpenAPI and TypeScript contract are in sync.")
