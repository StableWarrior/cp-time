"""Exercise readiness through Nginx and PostgreSQL persistence across a DB restart."""

import json
import time
import urllib.request

from db_tools import ROOT, compose, database_name, inventory, print_result, query


def main():
    port = "8080"
    for line in (ROOT / ".env").read_text().splitlines():
        if line.startswith("HTTP_PORT="):
            port = line.partition("=")[2]
    url = f"http://127.0.0.1:{port}/api/v1/health/ready/"
    with urllib.request.urlopen(url, timeout=5) as response:
        assert response.status == 200
        assert json.load(response) == {"status": "ok"}
    name = database_name()
    before = inventory(name)
    assert before.get("django_migrations", 0) > 0
    assert query(name, "SELECT 1") == "1"
    compose("restart", "db")
    deadline = time.monotonic() + 45
    while True:
        try:
            with urllib.request.urlopen(url, timeout=5) as response:
                if response.status == 200:
                    break
        except (OSError, urllib.error.URLError):
            pass
        if time.monotonic() >= deadline:
            raise SystemExit("Readiness did not recover after database restart")
        time.sleep(1)
    assert inventory(name) == before, "Database rows changed across restart"
    print_result({"readiness": "ok", "sql": "ok", "persistence_after_restart": "ok"})


if __name__ == "__main__":
    main()
