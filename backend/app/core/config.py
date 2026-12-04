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
    # Vide = pas d'Ollama dans Docker (prod sur Mac : il n'aurait pas accès au GPU).
    ollama_base_url: str | None = "http://ollama:11434"  # conteneur Ollama du docker-compose
    ollama_host_url: str | None = None  # Ollama installé sur la machine hôte (ex : le Mac, GPU)
    ollama_docker_gpu: bool = False  # le conteneur Ollama dispose d'un GPU NVIDIA (prod Linux)

    # Profil du catalogue de modèles à insérer au premier démarrage (voir app/catalog.yaml) :
    # « standard » (machine de 16 à 32 Go) ou « large » (GPU de 24 Go, Mac de 48 Go et plus).
    # Anciens noms acceptés : dev = standard, prod = large.
    catalog_profile: Literal["standard", "large", "dev", "prod"] = "standard"
    # Au démarrage du worker, télécharger les modèles activés absents du serveur utilisé (prod)
    pull_models_on_start: bool = False

    # --- Monitoring ---
    monitoring_interval_seconds: int = 10  # fréquence des relevés (machine, serveurs Ollama)
    monitoring_retention_days: int = 90  # durée de conservation des relevés
    # /proc de la machine hôte monté dans le worker (ex : /host/proc) : sert au débit réseau
    host_proc_path: str | None = None
    # Agent de mesure du Mac (make host-agent) : vrai GPU, mémoire et processeur du Mac
    host_agent_url: str | None = None
    monitoring_live_seconds: float = 2  # fréquence des mesures en direct

    # --- Recherche sur Internet (bouton « Internet » du chat). Vide = désactivée.
    searxng_url: str | None = None  # moteur SearXNG du docker-compose : http://searxng:8080

    # --- Export des réponses en PDF / Word (en-tête, pied de page, titres) ---
    export_brand: str = "Jarvis"  # ex. : le nom de l'agence
    export_color: str = Field("#2563eb", pattern=r"^#[0-9A-Fa-f]{6}$")  # couleur principale

    # --- Base de connaissances (RAG) ---
    documents_dir: str = "/data/documents"  # fichiers envoyés (volume Docker)
    max_upload_mb: int = 100  # taille maximale d'un fichier

    # Origines autorisées (séparées par des virgules)
    cors_origins: str = "http://localhost:5173"

    @property
    def is_dev(self) -> bool:
        return self.jarvis_env == "dev"

    @property
    def catalog_key(self) -> str:
        return {"dev": "standard", "prod": "large"}.get(self.catalog_profile, self.catalog_profile)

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
