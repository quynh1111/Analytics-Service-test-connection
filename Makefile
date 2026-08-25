.PHONY: compose-up compose-down test-compose health lint logs

compose-up:
	docker compose up -d --build

compose-down:
	docker compose down

test-compose:
	npm run test:compose

health:
	@echo "Checking Analytics Service..."
	@curl -s http://localhost:8000/health
	@echo "\nChecking IoT Service..."
	@curl -s http://localhost:8001/health
	@echo "\nChecking AI Service..."
	@curl -s http://localhost:9000/health
	@echo "\nChecking Core Business Service..."
	@curl -s http://localhost:8003/health
	@echo "\nChecking Access Gate Service..."
	@curl -s http://localhost:8004/health
	@echo "\nChecking PostgreSQL DB..."
	@docker exec fit4110-db-lab05 pg_isready -U analytics_user

lint:
	npm run lint:openapi

logs:
	docker compose logs -f