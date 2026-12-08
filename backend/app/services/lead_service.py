"""Заявки отдельно от спортивных аккаунтов; outbox не теряется при сбое доставки."""

import json
import uuid
from asyncio import to_thread
from datetime import UTC, datetime, timedelta
from typing import Protocol
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.lead import LeadRequest
from app.schemas.lead import LeadCreateIn
from app.services.auth_service import normalize_identifier
from app.services.notify_service import EmailNotifier, NotifyError


class LeadDeliveryError(RuntimeError):
    pass


class LeadNotifier(Protocol):
    async def send(self, lead_id: uuid.UUID) -> None: ...


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class OwnerLeadNotifier:
    @staticmethod
    def _telegram(token: str, message: str) -> bool:
        body = json.dumps(
            {"chat_id": settings.lead_telegram_chat_id, "text": message, "disable_web_page_preview": True}
        ).encode()
        request = Request(
            f"https://api.telegram.org/bot{quote(token, safe=':')}/sendMessage",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        # urllib не пишет URL в INFO-лог, в отличие от httpx; token не попадёт в журналы.
        try:
            with build_opener(_NoRedirect()).open(request, timeout=10) as response:
                result = json.loads(response.read(16384))
                return isinstance(result, dict) and result.get("ok") is True
        except (URLError, OSError, ValueError):
            return False

    async def send(self, lead_id: uuid.UUID) -> None:
        # Внешний канал получает только факт заявки, не её персональные данные.
        text = f"Новая заявка PlayerPro\nНомер: {lead_id}"
        token = settings.lead_telegram_bot_token.get_secret_value()
        if token and settings.lead_telegram_chat_id:
            if await to_thread(self._telegram, token, text):
                return
        if settings.lead_notify_email:
            try:
                await EmailNotifier().deliver(settings.lead_notify_email, "Новая заявка PlayerPro", text)
                return
            except NotifyError:
                pass
        raise LeadDeliveryError("Канал уведомлений недоступен или не настроен")


async def submit(db: AsyncSession, data: LeadCreateIn) -> LeadRequest:
    try:
        return await _save_request(db, data)
    except SQLAlchemyError:
        await db.rollback()
        # Исключение SQLAlchemy может содержать INSERT-параметры с контактами.
        raise HTTPException(
            status_code=503, detail="Не удалось сохранить заявку. Попробуйте позже."
        ) from None


async def _save_request(db: AsyncSession, data: LeadCreateIn) -> LeadRequest:
    _, contact = normalize_identifier(data.contact)
    values = data.model_dump(exclude={"submission_id", "consent", "website"})
    values["contact"] = contact
    inserted = await db.scalar(
        insert(LeadRequest)
        .values(id=data.submission_id, **values, next_attempt_at=datetime.now(UTC))
        .on_conflict_do_nothing(index_elements=[LeadRequest.id])
        .returning(LeadRequest.id)
    )
    row = await db.get(LeadRequest, data.submission_id)
    if inserted is None and any(getattr(row, field) != value for field, value in values.items()):
        raise HTTPException(status_code=409, detail="Заявка уже отправлена. Обновите форму для новой заявки.")
    await db.commit()
    return row


async def deliver_one(db: AsyncSession, lead_id: uuid.UUID, notifier: LeadNotifier) -> None:
    now = datetime.now(UTC)
    row = await db.scalar(
        select(LeadRequest).where(LeadRequest.id == lead_id).with_for_update(skip_locked=True)
    )
    if row is None or row.delivery_status == "delivered" or row.delivery_attempts >= 8:
        return
    if row.next_attempt_at and row.next_attempt_at > now:
        return
    row.delivery_attempts += 1
    attempts = row.delivery_attempts
    row.delivery_status = "processing"
    row.next_attempt_at = now + timedelta(minutes=2)
    await db.commit()  # Никакой открытой транзакции на время внешнего HTTP/SMTP.
    try:
        await notifier.send(lead_id)
    except LeadDeliveryError:
        row.delivery_status = "failed"
        row.next_attempt_at = now + timedelta(minutes=min(2**attempts, 120))
    else:
        row.delivery_status = "delivered"
        row.delivered_at = datetime.now(UTC)
        row.next_attempt_at = None
    await db.commit()


async def deliver_due(db: AsyncSession, notifier: LeadNotifier) -> int:
    ids = list(
        await db.scalars(
            select(LeadRequest.id)
            .where(
                LeadRequest.delivery_status != "delivered",
                LeadRequest.delivery_attempts < 8,
                LeadRequest.next_attempt_at <= datetime.now(UTC),
            )
            .order_by(LeadRequest.next_attempt_at)
            .limit(20)
        )
    )
    for lead_id in ids:
        await deliver_one(db, lead_id, notifier)
    return len(ids)


async def cleanup_old(db: AsyncSession) -> None:
    await db.execute(
        delete(LeadRequest).where(LeadRequest.created_at < datetime.now(UTC) - timedelta(days=180))
    )
    await db.commit()
