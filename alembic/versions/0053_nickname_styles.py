"""Cache Twitch chat colors and public 7TV paints."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0053"
down_revision = "0052"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "nickname_styles",
        sa.Column("twitch_id", sa.Text(), primary_key=True),
        sa.Column("color", sa.Text()),
        sa.Column("color_at", sa.DateTime()),
        sa.Column("paint", JSONB()),
        sa.Column("refresh_at", sa.DateTime()),
    )
    op.create_index("ix_profiles_current_lower_login", "user_profiles",
                    [sa.text("lower(login)")], postgresql_where=sa.text("is_current"))


def downgrade():
    op.drop_index("ix_profiles_current_lower_login", table_name="user_profiles")
    op.drop_table("nickname_styles")
