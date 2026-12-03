"""Package portable source files; never include the working database or local secrets."""

import argparse
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
DIRECTORIES = ("apps", "packages", "infrastructure", "tests", ".github")
FILES = (
    "README.md",
    "Makefile",
    "docker-compose.yml",
    "package.json",
    "pnpm-lock.yaml",
    "pnpm-workspace.yaml",
    "tsconfig.json",
    "playwright.config.ts",
    "eslint.config.mjs",
    ".dockerignore",
    ".editorconfig",
    ".env.example",
    ".gitignore",
    ".node-version",
    ".prettierignore",
    ".prettierrc.json",
    "docs/REQUIREMENTS.md",
    "docs/UI_REQUIREMENTS.md",
    "legacy/source-manifest.json",
)
EXCLUDED_DIRS = {
    "node_modules",
    ".next",
    "dist",
    "build",
    ".venv",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".uv-cache",
    ".tools",
    ".pnpm-store",
    ".git",
    ".idea",
    ".vscode",
    ".codex",
    ".agents",
    "backups",
    "outputs",
    "test-results",
    "playwright-report",
    "htmlcov",
}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".tsbuildinfo", ".log", ".dump", ".zip", ".bak"}
TEMPLATES = {
    "apps/backend/apps/reports/templates/official.xlsx",
    "apps/backend/apps/reports/templates/one_c.xlsx",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def source_paths():
    paths = [ROOT / name for name in FILES]
    for directory in DIRECTORIES:
        for current, folders, files in os.walk(ROOT / directory, followlinks=False):
            folders[:] = sorted(
                name
                for name in folders
                if name not in EXCLUDED_DIRS and not (Path(current) / name).is_symlink()
            )
            for name in sorted(files):
                path = Path(current) / name
                relative = path.relative_to(ROOT).as_posix()
                if (
                    name in {".DS_Store", ".coverage", "AGENTS.md", "README.md"}
                    or name.startswith(".env")
                    or path.suffix in EXCLUDED_SUFFIXES
                    or (path.suffix == ".xlsx" and relative not in TEMPLATES)
                ):
                    continue
                paths.append(path)
    for path in paths:
        if path.is_symlink() or not path.is_file():
            raise SystemExit(
                f"Missing source file or unsupported symlink: {path.relative_to(ROOT)}"
            )
    return sorted(paths)


def local_secrets():
    """Check known local secrets without logging them or copying the environment file."""
    env = ROOT / ".env"
    if not env.exists():
        return []
    result = []
    for line in env.read_text().splitlines():
        key, separator, value = line.partition("=")
        if separator and ("PASSWORD" in key or "SECRET" in key or "TOKEN" in key):
            value = value.strip().strip("\"'")
            if len(value) >= 8:
                result.append(value.encode())
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs" / "handoff")
    args = parser.parse_args()
    now = datetime.now(ZoneInfo("Asia/Vladivostok"))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    target = args.output_dir / f"cp-time-handoff-{now:%Y-%m-%d}.zip"
    temporary = target.with_suffix(".zip.partial")
    secrets = local_secrets()
    entries = []
    try:
        with ZipFile(temporary, "w", ZIP_DEFLATED, compresslevel=9) as archive:
            for path in source_paths():
                relative = path.relative_to(ROOT).as_posix()
                data = path.read_bytes()
                if any(secret in data for secret in secrets):
                    raise SystemExit(f"Local secret detected in {relative}; archive not created")
                key_headers = [
                    b"-----BEGIN " + kind + b"PRIVATE KEY-----"
                    for kind in (b"", b"RSA ", b"EC ", b"OPENSSH ")
                ]
                if any(header in data for header in key_headers):
                    raise SystemExit(f"Private key detected in {relative}; archive not created")
                entries.append({"path": relative, "bytes": len(data), "sha256": digest(data)})
                archive.write(path, f"cp-time/{relative}")
            names = {entry["path"] for entry in entries}
            if not TEMPLATES <= names:
                raise SystemExit("Required XLSX templates are missing")
            manifest = {
                "format": "CP_TIME_HANDOFF_V1",
                "created_at": now.isoformat(),
                "instructions": "README.md",
                "database_included": False,
                "files": entries,
            }
            archive.writestr(
                "cp-time/HANDOFF-MANIFEST.json",
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            )
        with ZipFile(temporary) as archive:
            if archive.testzip() is not None:
                raise SystemExit("ZIP integrity check failed")
            for entry in entries:
                if digest(archive.read(f"cp-time/{entry['path']}")) != entry["sha256"]:
                    raise SystemExit(f"ZIP checksum mismatch: {entry['path']}")
        temporary.replace(target)
        checksum = target.with_suffix(".zip.sha256")
        checksum.write_text(f"{digest(target.read_bytes())}  {target.name}\n")
        print(
            json.dumps(
                {
                    "archive": str(target),
                    "checksum": str(checksum),
                    "files": len(entries),
                    "bytes": target.stat().st_size,
                },
                indent=2,
            )
        )
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
