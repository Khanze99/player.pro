import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database import Base
from app.models.enums import GlobalRole, InvitationStatus, TeamRole


class Invitation(Base):
    """Приглашение в организацию/команду: one-time, с TTL и преднастроенной ролью.

    Новый пользователь присоединяется при первом OTP-входе по identifier.
    Действующий аккаунт явно принимает или отклоняет приглашение в своей сессии.
    """

    __tablename__ = "invitations"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(invited_by, invited_by_system_admin_id) = 1",
            name="ck_invitation_exactly_one_sender",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    identifier: Mapped[str] = mapped_column(String(255), index=True)  # нормализованный email/phone
    name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id"), index=True)
    global_role: Mapped[GlobalRole] = mapped_column(String(16), default=GlobalRole.player)

    team_role: Mapped[TeamRole | None] = mapped_column(String(16), nullable=True)
    status: Mapped[InvitationStatus] = mapped_column(String(16), default=InvitationStatus.pending, index=True)
    invited_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    invited_by_system_admin_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("system_admins.id", name="fk_invitations_system_admin_id_system_admins"),
        nullable=True,
        index=True,
    )
    recipient_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE", name="fk_invitations_recipient_user_id_users"),
        nullable=True,
        index=True,
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    teams: Mapped[list["InvitationTeam"]] = relationship(
        lazy="selectin",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="InvitationTeam.team_id",
    )

    @property
    def team_ids(self) -> list[uuid.UUID]:
        return [target.team_id for target in self.teams]


class InvitationTeam(Base):
    """Все команды приглашения; общая роль хранится в Invitation.team_role."""

    __tablename__ = "invitation_teams"

    invitation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("invitations.id", ondelete="CASCADE"), primary_key=True
    )
    team_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("teams.id"), primary_key=True, index=True)
