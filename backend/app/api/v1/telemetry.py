from fastapi import APIRouter

from app.api.deps import CurrentUser
from app.schemas.telemetry import ClientEvent
from app.services import telemetry_service

router = APIRouter(prefix="/telemetry", tags=["telemetry"])


@router.post("/events", status_code=204)
async def record_event(data: ClientEvent, user: CurrentUser) -> None:
    await telemetry_service.client_event(user, data.platform, data.event)
