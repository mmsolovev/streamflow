"""Store Steam calendar dates and approximate release times."""

import sqlalchemy as sa
from alembic import op

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("game_metadata_igdb", sa.Column("steam_release_date", sa.Date()))
    op.add_column("game_metadata_igdb", sa.Column("steam_release_at", sa.DateTime(timezone=True)))


def downgrade():
    op.drop_column("game_metadata_igdb", "steam_release_at")
    op.drop_column("game_metadata_igdb", "steam_release_date")
