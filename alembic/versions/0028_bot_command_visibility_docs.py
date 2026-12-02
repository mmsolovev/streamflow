"""Add command access levels and detail-page content.

Revision ID: 0028
Revises: 0027
Create Date: 2026-11-27
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "0028"
down_revision: Union[str, None] = "0027"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("bot_commands", sa.Column("details", sa.Text(), nullable=True))
    op.add_column(
        "bot_commands",
        sa.Column(
            "examples",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "bot_commands",
        sa.Column(
            "access_level",
            sa.String(length=20),
            nullable=False,
            server_default="user",
        ),
    )
    op.create_check_constraint(
        "ck_bot_commands_access_level",
        "bot_commands",
        "access_level IN ('user', 'editor', 'admin')",
    )
    op.create_index(
        "ix_bot_commands_access_level", "bot_commands", ["access_level"]
    )
    op.execute(
        """
        UPDATE bot_commands
        SET description = regexp_replace(description, '^\\s*Команд(а|ы):\\s*', '', 'i')
        WHERE description ~* '^\\s*Команд(а|ы):'
        """
    )
    op.execute(
        """
        UPDATE bot_commands
        SET access_level = 'admin'
        WHERE name IN ('gpt', 'отбой', 'старт')
        """
    )


def downgrade() -> None:
    op.drop_index("ix_bot_commands_access_level", table_name="bot_commands")
    op.drop_constraint(
        "ck_bot_commands_access_level",
        "bot_commands",
        type_="check",
    )
    op.drop_column("bot_commands", "access_level")
    op.drop_column("bot_commands", "examples")
    op.drop_column("bot_commands", "details")
