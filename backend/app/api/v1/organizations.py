import uuid

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession
from app.schemas.organization import (
    IncomingInvitationPageOut,
    InvitationCreateIn,
    InvitationOut,
    OrganizationCreateIn,
    OrganizationOut,
)
from app.services import invitations_service, organizations_service

router = APIRouter(prefix="/organizations", tags=["organizations"])


@router.post("", response_model=OrganizationOut, status_code=201)
async def create_organization(data: OrganizationCreateIn, user: CurrentUser, db: DbSession):
    return await organizations_service.create_organization(db, user, data)


@router.get("/me", response_model=OrganizationOut)
async def my_organization(user: CurrentUser, db: DbSession):
    return await organizations_service.get_my_organization(db, user)


@router.get("/invites/me", response_model=IncomingInvitationPageOut)
async def incoming_invites(
    user: CurrentUser,
    db: DbSession,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=50),
):
    return await invitations_service.list_incoming(db, user, page=page, size=size)


@router.post("/invites/{invitation_id}/accept", response_model=InvitationOut)
async def accept_invite(invitation_id: uuid.UUID, user: CurrentUser, db: DbSession):
    return await invitations_service.accept_invitation(db, user, invitation_id)


@router.post("/invites/{invitation_id}/decline", response_model=InvitationOut)
async def decline_invite(invitation_id: uuid.UUID, user: CurrentUser, db: DbSession):
    return await invitations_service.decline_invitation(db, user, invitation_id)


@router.post("/invites", response_model=InvitationOut, status_code=201)
async def create_invite(data: InvitationCreateIn, user: CurrentUser, db: DbSession):
    """Администратор или тренер выбранных команд приглашает пользователя."""
    return await invitations_service.create_invitation(db, user, data)
