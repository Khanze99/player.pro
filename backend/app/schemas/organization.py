import uuid
from datetime import datetime

from pydantic import BaseModel, Field, model_validator

from app.models.enums import STAFF_ROLES, GlobalRole, TeamRole


class OrganizationCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    timezone: str = "UTC"
    locale: str = "ru"


class OrganizationOut(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    name: str
    timezone: str
    locale: str


class InvitationCreateIn(BaseModel):
    model_config = {"extra": "forbid"}

    identifier: str = Field(min_length=3, max_length=255)  # телефон или email
    name: str | None = Field(default=None, max_length=255)
    global_role: GlobalRole = GlobalRole.player
    team_role: TeamRole | None = None
    team_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def validate_teams(self) -> "InvitationCreateIn":
        if len(set(self.team_ids)) != len(self.team_ids):
            raise ValueError("Команды не должны повторяться")
        if self.team_ids:
            if self.global_role == GlobalRole.admin:
                raise ValueError("Администратора приглашают в организацию без команд")
            if self.global_role == GlobalRole.player:
                if len(self.team_ids) != 1 or self.team_role != TeamRole.athlete:
                    raise ValueError("Для игрока выберите одну команду и роль athlete")
            elif self.team_role not in STAFF_ROLES:
                raise ValueError("Для штаба укажите командную роль тренера или врача")
        elif self.global_role == GlobalRole.staff or self.team_role is not None:
            raise ValueError("Для командной роли выберите хотя бы одну команду")
        return self


class InvitationLabelOut(BaseModel):
    id: uuid.UUID
    name: str


class IncomingInvitationOut(BaseModel):
    id: uuid.UUID
    organization: InvitationLabelOut
    invited_by: InvitationLabelOut
    global_role: GlobalRole
    team_role: TeamRole | None
    teams: list[InvitationLabelOut]
    expires_at: datetime
    can_accept: bool


class IncomingInvitationPageOut(BaseModel):
    items: list[IncomingInvitationOut]
    total: int
    page: int
    size: int


class InvitationOut(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    identifier: str
    name: str | None
    global_role: GlobalRole
    team_role: TeamRole | None
    status: str
    expires_at: datetime
    team_ids: list[uuid.UUID]
