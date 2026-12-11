# Docker Compose v2 (`docker compose`, not legacy `docker-compose`).
.PHONY: dev prod prod-pull prod-migrate prod-logs migrate test lint logs sync-now shell

dev:
	docker compose up --build

# Production: STANDALONE prod file only (never layer over docker-compose.yml).
# Set IMAGE_TAG=<git-sha> to pin/roll back; defaults to latest.
prod:
	docker compose -f docker-compose.prod.yml pull
	docker compose -f docker-compose.prod.yml run --rm web python manage.py migrate --no-input
	docker compose -f docker-compose.prod.yml run --rm web python manage.py collectstatic --no-input
	docker compose -f docker-compose.prod.yml up -d
	curl -fsS http://127.0.0.1/healthz

prod-pull:
	docker compose -f docker-compose.prod.yml pull

prod-migrate:
	docker compose -f docker-compose.prod.yml run --rm web python manage.py migrate --no-input

prod-logs:
	docker compose -f docker-compose.prod.yml logs -f --tail=100

migrate:
	docker compose exec web python manage.py migrate --no-input

# Tests run on the host (pytest is in requirements-dev.txt, not in the prod image).
test:
	pytest odoo_sync/tests myapp/tests.py

lint:
	ruff check .

logs:
	docker compose logs -f

sync-now:
	curl -X POST -H "Content-Type: application/json" -d '{"sync_type": "full"}' http://localhost:8000/api/v1/odoo-sync/sync/trigger/

shell:
	docker compose exec web python manage.py shell
