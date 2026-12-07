"""move_invitation_teams_drop_team_id

Revision ID: 860885213366
Revises: 3f9a0ef3c0e5
Create Date: 2026-12-07 00:01:25.765975

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "860885213366"
down_revision: str | None = "3f9a0ef3c0e5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("LOCK TABLE invitations, invitation_teams IN ACCESS EXCLUSIVE MODE")
    op.execute(
        sa.text(
            "INSERT INTO invitation_teams (invitation_id, team_id) "
            "SELECT id, team_id FROM invitations WHERE team_id IS NOT NULL "
            "ON CONFLICT (invitation_id, team_id) DO NOTHING"
        )
    )
    op.drop_constraint("invitations_team_id_fkey", "invitations", type_="foreignkey")
    op.drop_column("invitations", "team_id")


def downgrade() -> None:
    op.execute("LOCK TABLE invitations, invitation_teams IN ACCESS EXCLUSIVE MODE")
    op.add_column("invitations", sa.Column("team_id", sa.UUID(), autoincrement=False, nullable=True))
    op.create_foreign_key("invitations_team_id_fkey", "invitations", "teams", ["team_id"], ["id"])
    # Возвращаем промежуточную схему: одна команда в поле, остальные — в таблице.
    op.execute(
        sa.text(
            "UPDATE invitations i SET team_id = ("
            "SELECT t.team_id FROM invitation_teams t WHERE t.invitation_id = i.id "
            "ORDER BY t.team_id LIMIT 1)"
        )
    )
    op.execute(
        sa.text(
            "DELETE FROM invitation_teams t USING invitations i "
            "WHERE t.invitation_id = i.id AND t.team_id = i.team_id"
        )
    )
