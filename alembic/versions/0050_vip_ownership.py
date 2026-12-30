"""Coordinate VIP ownership across workers and prize sources."""
import sqlalchemy as sa
from alembic import op

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "vip_ownership",
        sa.Column("broadcaster_id", sa.Text(), primary_key=True),
        sa.Column("twitch_id", sa.Text(), primary_key=True),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("reference", sa.Text(), nullable=False),
    )
    # Never choose a winner when multiple mechanisms claim the same VIP.
    op.execute("""
        INSERT INTO vip_ownership (broadcaster_id, twitch_id, source, reference)
        SELECT channel, viewer,
               CASE WHEN count(*) = 1 THEN min(source) ELSE 'conflict' END,
               CASE WHEN count(*) = 1 THEN min(ref)
                    ELSE string_agg(source || ':' || ref, ',' ORDER BY source, ref) END
        FROM (
            SELECT broadcaster_id AS channel, twitch_id AS viewer, 'lotto' AS source, id::text AS ref
            FROM lotto_tickets
            WHERE vip_status IN ('checking','pending','active','removing','review')
            UNION ALL
            SELECT c.twitch_user_id, u.twitch_user_id, 'pool', e.id::text
            FROM vip_steal_pool_entries e
            JOIN vip_steal_settings s ON s.id = e.settings_id
            JOIN users c ON c.id = s.streamer_id
            JOIN users u ON u.id = e.user_id
            WHERE e.revoked_at IS NULL
            UNION ALL
            SELECT c.twitch_user_id, u.twitch_user_id, 'pool_attempt', a.id::text
            FROM vip_steal_attempts a
            JOIN vip_steal_settings s ON s.id = a.settings_id
            JOIN users c ON c.id = s.streamer_id
            JOIN users u ON u.id = a.user_id
            WHERE a.status IN ('applying','needs_review') AND a.pool_entry_id IS NULL
        ) claims
        WHERE channel IS NOT NULL AND viewer IS NOT NULL
        GROUP BY channel, viewer
    """)


def downgrade():
    op.drop_table("vip_ownership")
