"""« Rapide » = modèle par défaut, « Fort » = Gemma 4 31B ; fin des alias « -rapide »

Revision ID: 8d2a4c6e1f57
Revises: 5c1f7e2a9b30
Create Date: 2026-12-08 18:00:00.000000

Les modèles « X-rapide » étaient le même modèle que « X », réflexion coupée : le bouton
« Réflexion » du chat les remplace. Ils sont supprimés ; les conversations qui les utilisaient
passent sur le modèle d'origine (aucune conversation ni aucun message n'est supprimé), et le rôle
« Rapide » qu'ils tenaient aussi. Gemma 4 31B devient « Fort » s'il est déclaré.
"""
from collections.abc import Sequence

from alembic import op

revision: str = '8d2a4c6e1f57'
down_revision: str | None = '5c1f7e2a9b30'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ALIASES = {'gemma-4-31b-rapide': 'gemma-4-31b', 'qwen3.5-9b-rapide': 'qwen3.5-9b'}


def upgrade() -> None:
    for alias, base in ALIASES.items():
        same = (
            f"(SELECT b.id FROM llm_models b JOIN llm_models a ON a.provider_id = b.provider_id "
            f"WHERE a.id = {{col}} AND b.tag = '{base}' LIMIT 1)"
        )
        aliases = f"(SELECT id FROM llm_models WHERE tag = '{alias}')"
        op.execute(
            f"UPDATE conversations SET model_id = {same.format(col='conversations.model_id')} "
            f"WHERE model_id IN {aliases}"
        )
        op.execute(
            f"UPDATE llm_models b SET is_default_fast = true FROM llm_models a "
            f"WHERE a.tag = '{alias}' AND a.is_default_fast AND b.provider_id = a.provider_id AND b.tag = '{base}'"
        )
        # Relevés de requêtes : model_id ON DELETE SET NULL (le nom du modèle reste dans le relevé)
        op.execute(f"DELETE FROM llm_models WHERE tag = '{alias}'")
    op.execute(
        "UPDATE llm_models SET is_default_strong = (tag = 'gemma-4-31b') "
        "WHERE EXISTS (SELECT 1 FROM llm_models WHERE tag = 'gemma-4-31b')"
    )
    # Plus de « Rapide » du tout (il était tenu par un alias sans modèle d'origine) : le 9B s'il existe
    op.execute(
        "UPDATE llm_models SET is_default_fast = true WHERE tag = 'qwen3.5-9b' "
        "AND NOT EXISTS (SELECT 1 FROM llm_models WHERE is_default_fast)"
    )


def downgrade() -> None:
    # Les alias se redéclarent tout seuls s'ils sont de nouveau servis par vLLM.
    pass
