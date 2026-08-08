.PHONY: help build up down logs restart shell check psql clean local-up local-down local-logs local-restart local-psql

# Production (на VPS) — docker-compose.prod.yml
PROD_COMPOSE = docker compose -f docker-compose.prod.yml
# Локальные тесты (на маке) — docker-compose.yml + .env.local
LOCAL_COMPOSE = docker compose --env-file .env.local

help: ## Показать список команд
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}'

# ===== Линтеры и тесты (локально, без Docker) =====

check: ## ruff + mypy + pytest
	.venv/bin/ruff check bot/ && \
	.venv/bin/mypy bot/ && \
	.venv/bin/python -m pytest -x

lint: ## только ruff
	.venv/bin/ruff check bot/

typecheck: ## только mypy
	.venv/bin/mypy bot/

test: ## только pytest
	.venv/bin/python -m pytest -x

# ===== PRODUCTION (на VPS) =====

prod-build: ## собрать образ для production
	$(PROD_COMPOSE) build

prod-up: ## поднять бот + PostgreSQL (production)
	$(PROD_COMPOSE) up -d --build

prod-down: ## остановить production
	$(PROD_COMPOSE) down

prod-logs: ## логи бота (production), follow
	$(PROD_COMPOSE) logs -f --tail=100 bot

prod-restart: ## перезапустить бота (production)
	$(PROD_COMPOSE) restart bot

prod-psql: ## зайти в psql PostgreSQL (production)
	docker exec -it hb-postgres psql -U hb_bot -d hb_bot

# ===== ЛОКАЛЬНЫЕ ТЕСТЫ (на маке) =====

local-up: ## поднять тестовый бот + PostgreSQL (через .env.local)
	$(LOCAL_COMPOSE) up -d --build

local-down: ## остановить тестовое окружение
	$(LOCAL_COMPOSE) down

local-logs: ## логи тестового бота, follow
	$(LOCAL_COMPOSE) logs -f --tail=100 bot

local-restart: ## перезапустить тестовый бот
	$(LOCAL_COMPOSE) restart bot

local-psql: ## зайти в psql тестового PostgreSQL
	docker exec -it hb-postgres-local psql -U hb_bot -d hb_bot

# ===== Очистка =====

clean: ## удалить dangling-образы и кэш Docker
	docker image prune -f
