"""vLLM seul moteur : retrait des serveurs et modèles de l'ancien moteur

Revision ID: 5c1f7e2a9b30
Revises: 467bbb0488f8
Create Date: 2026-12-08 10:00:00.000000

Supprime les serveurs de type « ollama » et leurs modèles (les conversations qui les utilisaient
sont conservées : leur modèle redevient « Fort » par défaut), les tâches de téléchargement de
modèles, le réglage « keep_alive » des modèles et les mesures de mémoire des modèles chargés
(non fournies par vLLM). Aucune conversation, aucun message ni document n'est supprimé.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '5c1f7e2a9b30'
down_revision: str | None = '467bbb0488f8'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("DELETE FROM jobs WHERE kind = 'pull_model'")
    # conversations.model_id et monitoring_llm_requests.model_id : ON DELETE SET NULL
    op.execute(
        "DELETE FROM llm_models WHERE provider_id IN (SELECT id FROM llm_providers WHERE kind = 'ollama')"
    )
    # Relevés par serveur : ON DELETE CASCADE ; requêtes : provider_id ON DELETE SET NULL
    op.execute("DELETE FROM llm_providers WHERE kind = 'ollama'")
    op.execute("UPDATE llm_models SET params = params - 'keep_alive' WHERE params ? 'keep_alive'")
    op.drop_column('monitoring_provider_samples', 'ram_bytes')
    op.drop_column('monitoring_provider_samples', 'vram_bytes')


def downgrade() -> None:
    # Les serveurs et modèles supprimés ne sont pas recréés (ils se redéclarent dans l'interface).
    op.add_column(
        'monitoring_provider_samples',
        sa.Column('vram_bytes', sa.BigInteger(), nullable=False, server_default='0'),
    )
    op.add_column(
        'monitoring_provider_samples',
        sa.Column('ram_bytes', sa.BigInteger(), nullable=False, server_default='0'),
    )
