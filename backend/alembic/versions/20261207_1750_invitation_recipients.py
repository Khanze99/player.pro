"""invitation_recipients

Revision ID: 43edcf78c37a
Revises: 860885213366
Create Date: 2026-12-07 17:50:01.218209

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "43edcf78c37a"
down_revision: str | None = "860885213366"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("invitations", sa.Column("recipient_user_id", sa.Uuid(), nullable=True))
    op.create_index(
        op.f("ix_invitations_recipient_user_id"), "invitations", ["recipient_user_id"], unique=False
    )
    op.create_foreign_key(
        "fk_invitations_recipient_user_id_users",
        "invitations",
        "users",
        ["recipient_user_id"],
        ["id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    pending = op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM invitations WHERE status='pending' "
            "AND recipient_user_id IS NOT NULL)"
        )
    )
    if pending:
        raise RuntimeError("Accept, decline or revoke bound pending invitations before downgrade")
    op.drop_constraint("fk_invitations_recipient_user_id_users", "invitations", type_="foreignkey")
    op.drop_index(op.f("ix_invitations_recipient_user_id"), table_name="invitations")
    op.drop_column("invitations", "recipient_user_id")
