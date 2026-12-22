from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.api.deps import CurrentUser, DbSession
from app.models.enums import STAFF_ROLES, TeamRole
from app.schemas import appointments as dto
from app.services import appointments_service as service


async def private(response: Response):
    response.headers["Cache-Control"] = "no-store"
    try:
        yield
    except service.Denied as exc:
        raise HTTPException(403, "appointments_forbidden") from exc
    except service.Missing as exc:
        raise HTTPException(404, "not_found") from exc
    except service.Invalid as exc:
        raise HTTPException(422, str(exc)) from exc
    except service.Conflict as exc:
        raise HTTPException(409, str(exc)) from exc


router = APIRouter(prefix="/appointments", tags=["appointments"], dependencies=[Depends(private)])


async def owner(db: DbSession, user: CurrentUser) -> service.Schedule:
    return await service.Schedule.open(db, user, STAFF_ROLES)


async def player(db: DbSession, user: CurrentUser) -> service.Schedule:
    return await service.Schedule.open(db, user, {TeamRole.athlete})


Owner = Annotated[service.Schedule, Depends(owner)]
Player = Annotated[service.Schedule, Depends(player)]
Start = Annotated[date, Query(alias="from")]
End = Annotated[date, Query(alias="to")]


@router.get("/schedule/month", response_model=dto.Month)
async def month(schedule: Owner, month: Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}$")] = None):
    return await schedule.month(month)


@router.get("/schedule/day", response_model=dto.Day)
async def day(schedule: Owner, day: Annotated[date, Query(alias="date")]):
    return await schedule.day(day)


@router.post("/schedule/slots", response_model=dto.Changes, status_code=201)
async def publish(schedule: Owner, data: dto.Publish):
    return await schedule.publish(data)


@router.post("/schedule/slots/close", response_model=dto.Changes)
async def close(schedule: Owner, data: dto.Close):
    return await schedule.close(data)


@router.get("/specialists", response_model=dto.Directory)
async def specialists(
    schedule: Player,
    day: Annotated[date | None, Query(alias="date")] = None,
    role: TeamRole | None = None,
    cursor: Annotated[int, Query(ge=0, le=100000)] = 0,
):
    return await schedule.directory(role, day, cursor)


@router.get("/specialists/{specialist_id}/slots", response_model=dto.Options)
async def options(
    schedule: Player, specialist_id: UUID, start: Start, end: End, role: TeamRole | None = None
):
    return await schedule.options(specialist_id, (start, end), role)


@router.post("/slots/{slot_id}/book", response_model=dto.Visit, status_code=201)
async def book(schedule: Player, slot_id: UUID, data: dto.Book):
    return await schedule.book(slot_id, data)


@router.get("/mine", response_model=dto.Mine)
async def mine(schedule: Player, start: Start, end: End):
    return await schedule.mine(start, end)


@router.post("/bookings/{booking_id}/cancel", response_model=dto.Cancellation)
async def cancel(db: DbSession, user: CurrentUser, booking_id: UUID, data: dto.Command):
    schedule = await service.Schedule.open(db, user, STAFF_ROLES | {TeamRole.athlete})
    return await schedule.cancel(booking_id, data)
