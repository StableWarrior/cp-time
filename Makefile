.PHONY: up down check smoke backup restore-check api-types api-check handoff
up:
	docker compose up -d --build --wait
	docker compose exec -T nginx nginx -t
	docker compose exec -T nginx nginx -s reload
down:
	docker compose down
check:
	docker compose config --quiet
	docker compose run --rm --no-deps backend ruff check .
	docker compose run --rm --no-deps backend ruff format --check .
	docker compose run --rm --no-deps --volume "$(CURDIR)/infrastructure/scripts:/scripts:ro" backend ruff check /scripts --no-cache
	docker compose run --rm --no-deps --volume "$(CURDIR)/infrastructure/scripts:/scripts:ro" backend ruff format --check /scripts --no-cache
	docker compose run --rm --no-deps backend python manage.py check
	docker compose run --rm --no-deps backend python manage.py makemigrations --check --dry-run
	docker compose run --rm --no-deps migrate pytest
	docker compose exec -T backend python manage.py check_runtime_privileges
smoke:
	python3 infrastructure/scripts/smoke.py
backup:
	python3 infrastructure/scripts/backup.py
restore-check:
	python3 infrastructure/scripts/restore_check.py
api-types:
	docker compose exec -T backend python manage.py spectacular --validate --file /tmp/schema.yaml
	docker compose cp backend:/tmp/schema.yaml apps/backend/schema.yaml
	pnpm api:generate
api-check:
	python3 infrastructure/scripts/check_api.py
handoff:
	python3 infrastructure/scripts/package_handoff.py
