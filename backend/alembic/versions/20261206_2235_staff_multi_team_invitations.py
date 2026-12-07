"""staff_multi_team_invitations

Revision ID: 3f9a0ef3c0e5
Revises: a166d0a82820
Create Date: 2026-12-06 22:35:43.126046

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "3f9a0ef3c0e5"
down_revision: str | None = "a166d0a82820"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "invitation_teams",
        sa.Column("invitation_id", sa.Uuid(), nullable=False),
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["invitation_id"], ["invitations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["teams.id"],
        ),
        sa.PrimaryKeyConstraint("invitation_id", "team_id"),
    )
    op.create_index(op.f("ix_invitation_teams_team_id"), "invitation_teams", ["team_id"], unique=False)


def downgrade() -> None:
    pending = op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM invitation_teams t "
            "JOIN invitations i ON i.id = t.invitation_id WHERE i.status = 'pending')"
        )
    )
    if pending:
        raise RuntimeError("Accept or revoke pending multi-team invitations before downgrade")
    op.drop_index(op.f("ix_invitation_teams_team_id"), table_name="invitation_teams")
    op.drop_table("invitation_teams")
