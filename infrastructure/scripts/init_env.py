"""Generate local development secrets without displaying or overwriting them."""

import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    destination = ROOT / ".env"
    text = (ROOT / ".env.example").read_text()
    text = text.replace("POSTGRES_PASSWORD=\n", f"POSTGRES_PASSWORD={secrets.token_urlsafe(32)}\n")
    text = text.replace(
        "POSTGRES_RUNTIME_PASSWORD=\n", f"POSTGRES_RUNTIME_PASSWORD={secrets.token_urlsafe(32)}\n"
    )
    text = text.replace("DJANGO_SECRET_KEY=\n", f"DJANGO_SECRET_KEY={secrets.token_urlsafe(64)}\n")
    try:
        descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        current = destination.read_text()
        keys = {line.partition("=")[0] for line in current.splitlines() if "=" in line}
        additions = []
        if "POSTGRES_RUNTIME_USER" not in keys:
            additions.append("POSTGRES_RUNTIME_USER=cp_time_app")
        if "POSTGRES_RUNTIME_PASSWORD" not in keys:
            additions.append(f"POSTGRES_RUNTIME_PASSWORD={secrets.token_urlsafe(32)}")
        if additions:
            with destination.open("a") as stream:
                stream.write("\n" + "\n".join(additions) + "\n")
            os.chmod(destination, 0o600)
            print("Added missing runtime credentials; existing settings preserved.")
        else:
            print(".env already exists; preserved without changes.")
        return
    with os.fdopen(descriptor, "w") as stream:
        stream.write(text)
    print("Created .env with fresh local secrets (permissions 0600).")


if __name__ == "__main__":
    main()
