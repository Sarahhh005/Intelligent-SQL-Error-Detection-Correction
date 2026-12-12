# One-command platform. On Windows without make, use:  powershell -File scripts/up.ps1
.PHONY: up down logs ps test test-web openapi seed reset

up: .env
	docker compose up -d --build
	@echo ""
	@echo "Platform is starting. Open http://localhost  (API docs: http://localhost/api/docs)"
	@echo "Log in with DEMO_EMAIL / DEMO_PASSWORD from .env. Grafana: http://localhost:3000  Airflow: http://localhost:8080"

.env:
	@echo "No .env yet: copy .env.example to .env and set SILVER_SALT and JWT_SECRET." && exit 1

down:
	docker compose down

reset:          ## also deletes the databases, Kafka data and MinIO buckets
	docker compose down -v

logs:
	docker compose logs -f --tail=100 api web nginx

ps:
	docker compose ps

seed:
	docker compose run --rm api-seed

test:
	pytest -q

test-web:
	cd web && npm ci && npm run lint && npm run typecheck && npm run build

# Regenerate web/openapi.json and the TypeScript API types after changing the API.
openapi:
	python scripts/export_openapi.py
	cd web && npm run gen:api
