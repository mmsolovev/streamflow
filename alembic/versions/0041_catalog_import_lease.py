"""Coordinate CLI network preparation without keeping a connection checked out."""
from alembic import op
import sqlalchemy as sa

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "catalog_import_lease",
        sa.Column("id", sa.SmallInteger(), primary_key=True, autoincrement=False),
        sa.Column("token", sa.UUID(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("id = 1", name="ck_catalog_import_singleton"),
    )


def downgrade() -> None:
    op.drop_table("catalog_import_lease")
