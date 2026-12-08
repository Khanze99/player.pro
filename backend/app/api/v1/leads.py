from fastapi import APIRouter, Request

from app.api.deps import DbSession
from app.core.public_requests import limit_public_request
from app.schemas.lead import LeadAcceptedOut, LeadCreateIn
from app.services import lead_service

router = APIRouter(prefix="/leads", tags=["leads"])


@router.post("", response_model=LeadAcceptedOut, status_code=201)
async def submit_lead(data: LeadCreateIn, request: Request, db: DbSession) -> LeadAcceptedOut:
    await limit_public_request(request, "leads")
    row = await lead_service.submit(db, data)
    return LeadAcceptedOut(id=row.id)
