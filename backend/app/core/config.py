"""Configuration de l'application, lue depuis les variables d'environnement (.env)."""

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    # "dev" ou "prod" : active/désactive la doc Swagger, le rechargement auto, etc.
    jarvis_env: Literal["dev", "prod"] = "dev"

    # --- Base de données (PostgreSQL + pgvector) ---
    postgres_user: str = "jarvis"
    postgres_password: str = "jarvis"
    postgres_db: str = "jarvis"
    postgres_host: str = "db"
    postgres_port: int = 5432

    # --- Authentification ---
    jwt_secret: str = Field(min_length=32)
    jwt_expire_minutes: int = 60 * 24 * 7  # 7 jours

    # --- Premier superAdmin, créé au premier démarrage ---
    superadmin_email: str
    superadmin_password: str = Field(min_length=8)

    # --- LLM ---
    # Serveurs Ollama déclarés par la configuration (adresse resynchronisée à chaque démarrage).
    # Le serveur utilisé se choisit dans l'interface (Administration › Serveurs).
    ollama_base_url: str = "http://ollama:11434"  # conteneur Ollama du docker-compose
    ollama_host_url: str | None = None  # Ollama installé sur la machine hôte (ex : le Mac, GPU)

    # Profil du catalogue de modèles à insérer au premier démarrage (voir app/catalog.yaml)
    catalog_profile: Literal["dev", "prod"] = "dev"

    # --- Monitoring ---
    monitoring_interval_seconds: int = 10  # fréquence des relevés (machine, serveurs Ollama)
    monitoring_retention_days: int = 90  # durée de conservation des relevés
    # /proc de la machine hôte monté dans le worker (ex : /host/proc) : sert au débit réseau
    host_proc_path: str | None = None

    # --- Base de connaissances (RAG) ---
    documents_dir: str = "/data/documents"  # fichiers envoyés (volume Docker)
    max_upload_mb: int = 100  # taille maximale d'un fichier

    # Origines autorisées (séparées par des virgules)
    cors_origins: str = "http://localhost:5173"

    @property
    def is_dev(self) -> bool:
        return self.jarvis_env == "dev"

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+asyncpg",
            username=self.postgres_user,
            password=self.postgres_password,
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
