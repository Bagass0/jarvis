DEV  = docker compose
PROD = docker compose -f docker-compose.prod.yml --env-file .env.prod

.PHONY: help dev down logs worker-logs test migration migrate shell-db prod prod-down prod-logs

help: ## Affiche cette aide
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

# ---------------------------------------------------------------- DEV
dev: ## Lance tout (BDD, Ollama, backend, worker, frontend) dans Docker
	$(DEV) up -d --build
	@echo "\n  → Jarvis : http://localhost:$${FRONTEND_PORT:-5173}"
	@echo "    Serveur et modèles : Administration › Serveurs\n"

down: ## Arrête tout (les données et les modèles sont conservés)
	$(DEV) down

logs: ## Logs du backend, du worker et du frontend
	$(DEV) logs -f backend worker frontend

worker-logs: ## Logs du worker (téléchargements de modèles)
	$(DEV) logs -f worker

test: ## Lance les tests du backend
	$(DEV) exec backend pytest -q

migration: ## Crée une migration : make migration m="description"
	$(DEV) exec backend alembic revision --autogenerate -m "$(m)"

migrate: ## Applique les migrations
	$(DEV) exec backend alembic upgrade head

shell-db: ## Ouvre un terminal SQL sur la BDD
	$(DEV) exec db sh -c 'psql -U $$POSTGRES_USER -d $$POSTGRES_DB'

# ---------------------------------------------------------------- PROD
prod: ## Lance la production (serveur GPU)
	$(PROD) up -d --build

prod-down: ## Arrête la production
	$(PROD) down

prod-logs: ## Affiche les logs de production
	$(PROD) logs -f backend worker ollama
