DEV  = docker compose -f docker-compose.dev.yml
PROD = docker compose -f docker-compose.prod.yml --env-file .env.prod

.PHONY: help dev down logs front test migration migrate shell-db prod prod-down prod-logs

help: ## Affiche cette aide
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

# ---------------------------------------------------------------- DEV
dev: ## Lance le backend + la BDD (Docker)
	$(DEV) up -d --build

down: ## Arrête l'environnement de dev
	$(DEV) down

logs: ## Affiche les logs du backend
	$(DEV) logs -f backend

front: ## Lance le frontend (Vite, hors Docker)
	cd frontend && npm run dev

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
	$(PROD) logs -f backend ollama
