"""Outbox заявок: в брокере нет контактных данных, только периодический триггер."""

from app.celery_app import celery_app
from app.config import settings
from app.services import lead_service
from app.tasks import runtime


async def _deliver() -> dict:
    async with runtime.session_factory()() as db:
        await lead_service.cleanup_old(db)
        configured = bool(settings.lead_notify_email) or bool(
            settings.lead_telegram_bot_token.get_secret_value() and settings.lead_telegram_chat_id
        )
        count = await lead_service.deliver_due(db, lead_service.OwnerLeadNotifier()) if configured else 0
        return {"attempted": count, "configured": configured}


@celery_app.task(name="app.tasks.lead_tasks.deliver")
def deliver() -> dict:
    with runtime.redis_lock("leads-outbox", 120) as acquired:
        if not acquired:
            return {"skipped": True}
        return runtime.run_async(_deliver())
