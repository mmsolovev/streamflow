"""Persist data refresh schedules and their last outcomes."""

from alembic import op
import sqlalchemy as sa


revision = "0047"
down_revision = "0046"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("games", sa.Column("hltb_last_refresh_attempt_at", sa.DateTime()))
    op.create_table(
        "data_sync_schedules",
        sa.Column("name", sa.Text(), primary_key=True),
        sa.Column("next_run_at", sa.DateTime(), nullable=False),
        sa.Column("started_at", sa.DateTime()),
        sa.Column("finished_at", sa.DateTime()),
        sa.Column("last_success_at", sa.DateTime()),
        sa.Column("failure_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text()),
        sa.Column("lease_until", sa.DateTime()),
        sa.Column("run_id", sa.Uuid()),
        sa.Column("published_through", sa.DateTime()),
    )


def downgrade():
    op.drop_table("data_sync_schedules")
    op.drop_column("games", "hltb_last_refresh_attempt_at")
