"""Публичные заявки: сохранение без кабинета в приложении, доставка вне транзакции."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr
from sqlalchemy import func, select, text

from app.config import settings
from app.models import LeadRequest, Organization, User
from app.services import lead_service
from app.tasks.lead_tasks import deliver
from tests.conftest import register_user
from tests.test_invitation_migrations import _run


def payload(**changes):
    return {
        "submission_id": str(uuid.uuid4()),
        "name": "Тестовый контакт",
        "organization": "Демо-клуб",
        "contact": " TEST@example.com ",
        "role": "coach",
        "message": "Нужен показ продукта",
        "consent": True,
        "consent_version": "lead-2026-12-08",
        **changes,
    }


async def test_public_form_saves_contact_without_creating_account(client, db):
    response = await client.post("/api/v1/leads", json=payload())
    assert response.status_code == 201, response.text
    assert set(response.json()) == {"id", "accepted"}
    row = (await db.scalars(select(LeadRequest))).one()
    assert row.contact == "test@example.com" and row.delivery_status == "pending"
    assert row.consent_version == "lead-2026-12-08"
    assert await db.scalar(select(func.count()).select_from(User)) == 0
    assert await db.scalar(select(func.count()).select_from(Organization)) == 0


@pytest.mark.parametrize(
    "changes",
    [
        {"consent": False},
        {"consent_version": "other"},
        {"name": " "},
        {"contact": "not a contact"},
        {"role": "superadmin"},
        {"message": "a" * 1001},
        {"website": "bot.example"},
    ],
)
async def test_invalid_lead_does_not_save_or_send(client, db, changes):
    response = await client.post("/api/v1/leads", json=payload(**changes))
    assert response.status_code == 422, response.text
    assert await db.scalar(select(func.count()).select_from(LeadRequest)) == 0


async def test_retry_is_idempotent_and_cannot_overwrite_saved_contact(client, db):
    data = payload()
    for _ in range(2):
        response = await client.post("/api/v1/leads", json=data)
        assert response.status_code == 201
        assert response.json()["id"] == data["submission_id"]
    changed = await client.post("/api/v1/leads", json={**data, "name": "Другое имя"})
    assert changed.status_code == 409
    assert await db.scalar(select(func.count()).select_from(LeadRequest)) == 1


async def test_storage_error_never_reports_success_or_logs_contact(client, db, caplog):
    await db.execute(
        text(
            "CREATE OR REPLACE FUNCTION test_reject_lead() RETURNS trigger LANGUAGE plpgsql AS $$ "
            "BEGIN RAISE EXCEPTION 'rejected contact %', NEW.contact; END; $$"
        )
    )
    await db.execute(
        text(
            "CREATE TRIGGER test_reject_lead BEFORE INSERT ON lead_requests "
            "FOR EACH ROW EXECUTE FUNCTION test_reject_lead()"
        )
    )
    await db.commit()
    try:
        response = await client.post("/api/v1/leads", json=payload())
        assert response.status_code == 503
        assert "accepted" not in response.json()
        assert "test@example.com" not in caplog.text
        assert await db.scalar(select(func.count()).select_from(LeadRequest)) == 0
    finally:
        await db.execute(text("DROP TRIGGER test_reject_lead ON lead_requests"))
        await db.execute(text("DROP FUNCTION test_reject_lead()"))
        await db.commit()


async def test_parallel_retries_leave_one_saved_request(client, db):
    data = payload()
    results = await asyncio.gather(
        client.post("/api/v1/leads", json=data), client.post("/api/v1/leads", json=data)
    )
    assert [response.status_code for response in results] == [201, 201]
    assert await db.scalar(select(func.count()).select_from(LeadRequest)) == 1


async def test_downgrade_refuses_to_delete_saved_contacts(client, db):
    await client.post("/api/v1/leads", json=payload())
    with pytest.raises(RuntimeError, match="avoid losing contacts"):
        await _run(db, "20261208_2035_landing_leads.py", "downgrade")
    assert await db.scalar(select(func.count()).select_from(LeadRequest)) == 1


async def test_public_rate_limit_does_not_trust_spoofed_forwarded_ip(client, monkeypatch):
    monkeypatch.setattr(settings, "public_requests_per_hour", 2)
    monkeypatch.setattr(settings, "public_trusted_proxy_cidrs", "")
    for index in range(3):
        response = await client.post(
            "/api/v1/leads",
            json=payload(),
            headers={"X-Real-IP": f"192.0.2.{index}", "X-Forwarded-For": f"192.0.2.{index}"},
        )
        assert response.status_code == (201 if index < 2 else 429)


async def test_application_has_no_lead_read_or_management_api(client, db):
    created = await client.post("/api/v1/leads", json=payload())
    actor = await register_user(client, "admin@example.com")
    await client.post("/api/v1/organizations", json={"name": "Club admin"}, headers=actor["headers"])
    for headers in ({}, actor["headers"]):
        response = await client.get("/api/v1/leads", headers=headers)
        assert response.status_code == 405
        assert "test@example.com" not in response.text
        patched = await client.patch(
            f"/api/v1/leads/{created.json()['id']}", json={"status": "closed"}, headers=headers
        )
        assert patched.status_code == 404
    me = await client.get("/api/v1/auth/me", headers=actor["headers"])
    assert "can_manage_leads" not in me.json()
    row = await db.get(LeadRequest, uuid.UUID(created.json()["id"]))
    assert row.status == "new"


async def test_failed_delivery_keeps_lead_and_retries_outside_transaction(client, db):
    response = await client.post("/api/v1/leads", json=payload())
    lead_id = uuid.UUID(response.json()["id"])
    sent = []

    class FakeNotifier:
        async def send(self, value):
            assert not db.in_transaction()
            sent.append(value)
            if len(sent) == 1:
                raise lead_service.LeadDeliveryError("Fake transport unavailable")

    notifier = FakeNotifier()
    await lead_service.deliver_one(db, lead_id, notifier)
    row = await db.get(LeadRequest, lead_id)
    assert row.delivery_status == "failed" and row.contact == "test@example.com"
    row.next_attempt_at = datetime.now(UTC) - timedelta(seconds=1)
    await db.commit()
    await lead_service.deliver_one(db, lead_id, notifier)
    assert row.delivery_status == "delivered" and row.delivery_attempts == 2
    await lead_service.deliver_one(db, lead_id, notifier)
    assert sent == [lead_id, lead_id]


async def test_telegram_notification_contains_no_contact_data(client, monkeypatch, caplog):
    created = await client.post("/api/v1/leads", json=payload())
    messages = []
    token = "123456:example-token-not-a-real-secret"
    monkeypatch.setattr(settings, "lead_telegram_bot_token", SecretStr(token))
    monkeypatch.setattr(settings, "lead_telegram_chat_id", "123")

    def fake_send(_token, message):
        messages.append(message)
        return True

    monkeypatch.setattr(lead_service.OwnerLeadNotifier, "_telegram", staticmethod(fake_send))
    await lead_service.OwnerLeadNotifier().send(uuid.UUID(created.json()["id"]))
    assert messages == ["Новая заявка PlayerPro\nНомер: " + created.json()["id"]]
    for private in ("Тестовый контакт", "test@example.com", "Демо-клуб", "Нужен показ продукта", token):
        assert private not in messages[0]
    assert token not in caplog.text


async def test_unconfigured_outbox_keeps_request_without_using_attempts(client, db):
    created = await client.post("/api/v1/leads", json=payload())
    result = await asyncio.to_thread(deliver.run)
    assert result == {"attempted": 0, "configured": False}
    row = await db.get(LeadRequest, uuid.UUID(created.json()["id"]))
    assert row.delivery_status == "pending" and row.delivery_attempts == 0


async def test_trusted_proxy_uses_overwritten_client_ip(client, monkeypatch):
    monkeypatch.setattr(settings, "public_requests_per_hour", 1)
    monkeypatch.setattr(settings, "public_trusted_proxy_cidrs", "127.0.0.1/32")
    for index in range(2):
        response = await client.post(
            "/api/v1/leads", json=payload(), headers={"X-Real-IP": f"192.0.2.{index}"}
        )
        assert response.status_code == 201
    limited = await client.post("/api/v1/leads", json=payload(), headers={"X-Real-IP": "192.0.2.0"})
    assert limited.status_code == 429


async def test_telegram_failure_uses_email_notice_without_lead_details(client, monkeypatch):
    created = await client.post("/api/v1/leads", json=payload())
    monkeypatch.setattr(settings, "lead_telegram_bot_token", SecretStr("123456:example-token"))
    monkeypatch.setattr(settings, "lead_telegram_chat_id", "123")
    monkeypatch.setattr(settings, "lead_notify_email", "owner@example.com")
    monkeypatch.setattr(lead_service.OwnerLeadNotifier, "_telegram", staticmethod(lambda *_: False))
    messages = []

    async def fake_email(self, recipient, subject, text):
        messages.append((recipient, subject, text))

    monkeypatch.setattr(lead_service.EmailNotifier, "deliver", fake_email)
    await lead_service.OwnerLeadNotifier().send(uuid.UUID(created.json()["id"]))
    assert len(messages) == 1 and messages[0][0] == "owner@example.com"
    assert messages[0][2] == "Новая заявка PlayerPro\nНомер: " + created.json()["id"]
    for private in ("Тестовый контакт", "test@example.com", "Демо-клуб", "Нужен показ продукта"):
        assert private not in messages[0][2]


async def test_lead_retention_only_deletes_old_requests(client, db):
    first = await client.post("/api/v1/leads", json=payload())
    second = await client.post("/api/v1/leads", json=payload())
    row = await db.get(LeadRequest, uuid.UUID(first.json()["id"]))
    row.created_at = datetime.now(UTC) - timedelta(days=181)
    await db.commit()
    await lead_service.cleanup_old(db)
    assert await db.get(LeadRequest, uuid.UUID(second.json()["id"])) is not None
    assert await db.scalar(select(func.count()).select_from(LeadRequest)) == 1


async def test_lead_migration_round_trip_does_not_change_accounts(db):
    filename = "20261208_2035_landing_leads.py"
    await _run(db, filename, "downgrade")
    assert await db.scalar(text("SELECT to_regclass('lead_requests')")) is None
    await _run(db, filename, "upgrade")
    await db.commit()
    assert await db.scalar(text("SELECT to_regclass('lead_requests')")) == "lead_requests"
    assert await db.scalar(select(func.count()).select_from(User)) == 0
