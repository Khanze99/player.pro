import uuid
from datetime import date

from fastapi import APIRouter, UploadFile

from app.api.deps import CurrentUser, DbSession
from app.config import settings
from app.core import authz
from app.schemas.diary import AthleteDiary
from app.schemas.team import (
    LocationIn,
    LocationOut,
    MemberIn,
    MemberOut,
    TeamCreateIn,
    TeamOut,
    TeamUpdateIn,
    TransferIn,
)
from app.services import avatar_service, diary_service, teams_service

router = APIRouter(prefix="/teams", tags=["teams"])


@router.post("", response_model=TeamOut, status_code=201)
async def create_team(data: TeamCreateIn, user: CurrentUser, db: DbSession):
    await authz.require_org_admin(user)
    return await teams_service.create_team(db, user, data)


@router.get("", response_model=list[TeamOut])
async def my_teams(user: CurrentUser, db: DbSession):
    return await teams_service.list_my_teams(db, user)


@router.patch("/{team_id}", response_model=TeamOut)
async def update_team(team_id: uuid.UUID, data: TeamUpdateIn, user: CurrentUser, db: DbSession):
    """Название, вид спорта, короткое имя: только админ этой организации."""
    (team,) = await authz.require_org_admin_for_teams(db, user, team_id)
    return await teams_service.update_team(db, team, data)


@router.get("/{team_id}/members", response_model=list[MemberOut])
async def list_members(team_id: uuid.UUID, user: CurrentUser, db: DbSession):
    await authz.require_team_member(db, user, team_id)
    return await teams_service.list_members(db, team_id)


@router.put("/{team_id}/members/{athlete_id}/avatar", status_code=204)
async def set_athlete_avatar(
    team_id: uuid.UUID, athlete_id: uuid.UUID, file: UploadFile, user: CurrentUser, db: DbSession
):
    target = await authz.require_avatar_target(db, user, athlete_id, team_id=team_id)
    raw = await file.read(settings.avatar_max_upload_bytes + 1)
    await avatar_service.store(db, target, raw, file.content_type, actor=user)


@router.put("/{team_id}/members", status_code=204)
async def upsert_member(team_id: uuid.UUID, data: MemberIn, user: CurrentUser, db: DbSession):
    """Добавление/смена роли: админ организации или главный тренер."""
    team = await authz.get_team(db, team_id)
    if not authz.is_org_admin(user, team.org_id):
        await authz.require_team_role(db, user, team_id, {authz.TeamRole.head_coach})
    await teams_service.upsert_member(db, team, data.user_id, data.team_role, user.id)


@router.delete("/{team_id}/members/{user_id}", status_code=204)
async def remove_member(team_id: uuid.UUID, user_id: uuid.UUID, user: CurrentUser, db: DbSession):
    team = await authz.get_team(db, team_id)
    if not authz.is_org_admin(user, team.org_id):
        await authz.require_team_role(db, user, team_id, {authz.TeamRole.head_coach})
    await teams_service.remove_member(db, team_id, user_id, user.id)


@router.post("/{from_team_id}/members/{user_id}/transfer", response_model=MemberOut)
async def transfer_member(
    from_team_id: uuid.UUID, user_id: uuid.UUID, data: TransferIn, user: CurrentUser, db: DbSession
):
    """Перевод игрока между командами организации — только admin (docs/plan-player-transfer.md)."""
    from_team, to_team = await authz.require_org_admin_for_teams(db, user, from_team_id, data.to_team_id)
    return await teams_service.transfer_member(db, user, from_team, to_team, user_id, data)


@router.post("/{team_id}/locations", response_model=LocationOut, status_code=201)
async def create_location(team_id: uuid.UUID, data: LocationIn, user: CurrentUser, db: DbSession):
    await authz.require_team_coach(db, user, team_id)
    return await teams_service.create_location(db, team_id, data)


@router.get("/{team_id}/locations", response_model=list[LocationOut])
async def list_locations(team_id: uuid.UUID, user: CurrentUser, db: DbSession):
    await authz.require_team_member(db, user, team_id)
    return await teams_service.list_locations(db, team_id)


@router.get("/{team_id}/athletes/{athlete_id}/diary", response_model=AthleteDiary)
async def athlete_diary(
    team_id: uuid.UUID, athlete_id: uuid.UUID, end: date, user: CurrentUser, db: DbSession
):
    _, member = await authz.require_team_athlete_reader(db, user, team_id, athlete_id)
    return await diary_service.week(db, member, end)
