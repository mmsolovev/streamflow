"""Store release labels and Steam review counts for linked games."""

import sqlalchemy as sa
from alembic import op

revision = "0048"
down_revision = "0047"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("game_metadata_igdb", sa.Column("steam_release_label", sa.Text()))
    op.add_column("game_metadata_igdb", sa.Column("steam_review_count", sa.Integer()))
    op.add_column("game_metadata_igdb", sa.Column("steam_synced_at", sa.DateTime()))


def downgrade():
    op.drop_column("game_metadata_igdb", "steam_synced_at")
    op.drop_column("game_metadata_igdb", "steam_review_count")
    op.drop_column("game_metadata_igdb", "steam_release_label")
