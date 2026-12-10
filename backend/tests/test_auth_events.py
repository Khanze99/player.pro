import asyncio
import logging
import smtplib
import uuid

import pytest
from sqlalchemy import select

from app.config import settings
from app.core.auth_events import identifier_log_key
from app.models.user import User
from app.services import auth_service
from app.services.notify_service import EmailNotifier, NotifyError

EMAIL = "login-audit@example.com"
CODE = "842617"


def events(caplog):
    return [
        dict(part.split("=", 1) for part in r.getMessage().split())
        for r in caplog.records
        if r.name == "app.auth"
    ]


@pytest.fixture(autouse=True)
def diagnostics(caplog, monkeypatch):
    caplog.set_level(logging.INFO, logger="app.auth")
    monkeypatch.setattr(auth_service, "generate_otp_code", lambda: CODE)


async def test_request_can_be_found_by_user_id_without_logging_email_or_code(client, db, caplog):
    response = await client.post("/api/v1/auth/otp/request", json={"identifier": EMAIL})
    assert response.status_code == 200
    user = await db.scalar(select(User).where(User.email == EMAIL))
    requested = [e for e in events(caplog) if e["auth_event"] == "otp_requested"]
    assert len(requested) == 1
    assert requested[0]["user_id"] == str(user.id)
    assert requested[0]["identifier_key"] == identifier_log_key(EMAIL)
    assert EMAIL not in caplog.text and CODE not in caplog.text
    assert any(
        e["auth_event"] == "otp_delivery_skipped" and e["reason"] == "log_channel" for e in events(caplog)
    )
    assert not any(e["auth_event"] == "otp_dispatch_accepted" for e in events(caplog))


async def test_smtp_acceptance_is_logged_but_not_claimed_as_inbox_delivery(client, caplog, monkeypatch):
    monkeypatch.setattr(settings, "otp_email_channel", "email")
    monkeypatch.setattr(settings, "smtp_host", "smtp.test.invalid")
    monkeypatch.setattr(EmailNotifier, "_send", lambda self, message: None)
    response = await client.post("/api/v1/auth/otp/request", json={"identifier": EMAIL})
    assert response.status_code == 200
    accepted = [e for e in events(caplog) if e["auth_event"] == "otp_dispatch_accepted"]
    assert len(accepted) == 1 and accepted[0]["channel"] == "email"
    assert accepted[0]["reason"] == "smtp_accepted"
    assert EMAIL not in caplog.text and CODE not in caplog.text


async def test_delivery_failure_is_correlated_and_exception_text_is_not_logged(client, caplog, monkeypatch):
    class FailedNotifier:
        async def send_otp(self, recipient, code):
            raise NotifyError(f"private smtp reply {recipient} {code}")

    monkeypatch.setattr(settings, "otp_email_channel", "email")
    monkeypatch.setattr(auth_service, "get_notifier", lambda kind: FailedNotifier())
    response = await client.post("/api/v1/auth/otp/request", json={"identifier": EMAIL})
    assert response.status_code == 503
    failed = [e for e in events(caplog) if e["auth_event"] == "otp_request_rejected"]
    assert len(failed) == 1 and failed[0]["reason"] == "delivery_failed"
    assert failed[0]["user_id"] != "-"
    assert not any(e["auth_event"] == "otp_dispatch_accepted" for e in events(caplog))
    assert EMAIL not in caplog.text and CODE not in caplog.text


async def test_correct_code_and_completed_login_have_separate_events_without_tokens(client, caplog):
    await client.post("/api/v1/auth/otp/request", json={"identifier": EMAIL})
    caplog.clear()
    response = await client.post(
        "/api/v1/auth/otp/verify", json={"identifier": EMAIL, "code": CODE, "device_id": "audit-device-1234"}
    )
    assert response.status_code == 200
    logged = events(caplog)
    assert [e["auth_event"] for e in logged] == ["otp_verify_started", "otp_verified", "login_succeeded"]
    assert len({e["attempt_id"] for e in logged}) == 1
    assert logged[-1]["user_id"] != "-"
    for private in (
        EMAIL,
        CODE,
        "audit-device-1234",
        response.json()["access_token"],
        response.json()["refresh_token"],
    ):
        assert private not in caplog.text


async def test_wrong_code_is_logged_for_known_user_without_claiming_login(client, caplog):
    await client.post("/api/v1/auth/otp/request", json={"identifier": EMAIL})
    caplog.clear()
    response = await client.post(
        "/api/v1/auth/otp/verify",
        json={"identifier": EMAIL, "code": "000000", "device_id": "audit-device-1234"},
    )
    assert response.status_code == 400
    rejected = [e for e in events(caplog) if e["auth_event"] == "otp_verify_rejected"]
    assert rejected[0]["user_id"] != "-"
    assert rejected[0]["reason"] == "invalid_or_expired_code"
    assert not any(e["auth_event"] == "login_succeeded" for e in events(caplog))


async def test_unknown_user_verification_has_private_search_key(client, caplog):
    response = await client.post(
        "/api/v1/auth/otp/verify", json={"identifier": EMAIL, "code": CODE, "device_id": "audit-device-1234"}
    )
    assert response.status_code == 400
    rejected = [e for e in events(caplog) if e["auth_event"] == "otp_verify_rejected"][0]
    assert rejected["user_id"] == "-" and rejected["identifier_key"] == identifier_log_key(EMAIL)


async def test_rate_limit_retains_user_id_and_search_key(client, caplog, monkeypatch):
    monkeypatch.setattr(settings, "otp_requests_per_hour", 1)
    await client.post("/api/v1/auth/otp/request", json={"identifier": EMAIL})
    caplog.clear()
    response = await client.post("/api/v1/auth/otp/request", json={"identifier": EMAIL})
    assert response.status_code == 429
    rejected = [e for e in events(caplog) if e["auth_event"] == "otp_request_rejected"][0]
    assert rejected["user_id"] != "-" and rejected["reason"] == "rate_limited"


async def test_review_login_is_explicitly_not_email_delivery(client, caplog, monkeypatch):
    monkeypatch.setattr(settings, "review_login_identifiers", "audit-review@player-pro.ru")
    monkeypatch.setattr(settings, "review_otp_code", CODE)
    response = await client.post(
        "/api/v1/auth/otp/request", json={"identifier": "audit-review@player-pro.ru"}
    )
    assert response.status_code == 200
    skipped = [e for e in events(caplog) if e["auth_event"] == "otp_delivery_skipped"][0]
    assert skipped["channel"] == "review" and skipped["reason"] == "review_account"
    assert not any(e["auth_event"] == "otp_dispatch_accepted" for e in events(caplog))
    assert "audit-review@player-pro.ru" not in caplog.text and CODE not in caplog.text


async def test_blocked_account_attempt_is_logged(client, db, caplog):
    user = User(email=EMAIL, status="blocked")
    db.add(user)
    await db.commit()
    response = await client.post("/api/v1/auth/otp/request", json={"identifier": EMAIL})
    assert response.status_code == 403
    rejected = [e for e in events(caplog) if e["auth_event"] == "otp_request_rejected"][0]
    assert rejected["user_id"] == str(user.id) and rejected["reason"] == "account_blocked"


@pytest.mark.parametrize(
    "endpoint,payload",
    [
        ("request", {}),
        ("request", {"identifier": "not-an-email"}),
        ("verify", {"identifier": EMAIL, "code": "invalid", "device_id": "audit-device-1234"}),
    ],
)
async def test_invalid_input_is_audited_without_echoing_private_fields(client, caplog, endpoint, payload):
    response = await client.post(f"/api/v1/auth/otp/{endpoint}", json=payload)
    assert response.status_code == 422
    rejected = [e for e in events(caplog) if e["auth_event"] == f"otp_{endpoint}_rejected"]
    assert len(rejected) == 1
    assert rejected[0]["reason"] in {"invalid_payload", "invalid_identifier"}
    assert EMAIL not in caplog.text and "not-an-email" not in caplog.text
    detail = response.json()["detail"]
    if isinstance(detail, list):
        assert all("input" not in error for error in detail)


def test_identifier_key_is_stable_keyed_and_domain_separated(monkeypatch):
    monkeypatch.setattr(settings, "secret_key", "audit-test-secret-one")
    first = identifier_log_key(EMAIL)
    assert first == identifier_log_key(EMAIL) and len(first) == 32
    monkeypatch.setattr(settings, "secret_key", "audit-test-secret-two")
    assert first != identifier_log_key(EMAIL)


def test_smtp_exception_body_cannot_leak_contacts_or_code(caplog, monkeypatch):
    def fail(*args, **kwargs):
        raise smtplib.SMTPRecipientsRefused({EMAIL: (550, f"rejected {EMAIL} {CODE}")})

    monkeypatch.setattr(smtplib, "SMTP", fail)
    with caplog.at_level(logging.WARNING), pytest.raises(NotifyError):
        EmailNotifier()._send(EmailNotifier().build_message(EMAIL, "Code", CODE))
    assert EMAIL not in caplog.text and CODE not in caplog.text
    assert "SMTPRecipientsRefused" in caplog.text


async def test_parallel_attempts_have_distinct_ids(client, caplog):
    emails = ["audit-parallel-one@example.com", "audit-parallel-two@example.com"]
    responses = await asyncio.gather(
        *(client.post("/api/v1/auth/otp/request", json={"identifier": email}) for email in emails)
    )
    assert all(r.status_code == 200 for r in responses)
    requested = [e for e in events(caplog) if e["auth_event"] == "otp_requested"]
    assert len({e["attempt_id"] for e in requested}) == 2
    for e in requested:
        uuid.UUID(e["attempt_id"])


def test_lookup_script_normalizes_contact_and_only_prints_search_key(monkeypatch, capsys):
    from scripts import auth_log_key

    monkeypatch.setattr(
        auth_log_key, "getpass", lambda prompt: "<mailto:LOGIN-AUDIT@EXAMPLE.COM?subject=private>"
    )
    auth_log_key.main()
    captured = capsys.readouterr()
    assert captured.out.strip() == f"identifier_key={identifier_log_key(EMAIL)}"
    assert EMAIL not in captured.out and "private" not in captured.out


async def test_cache_error_is_safe_and_does_not_claim_success(client, caplog, monkeypatch):
    from redis.exceptions import RedisError

    from app.core.otp import MemoryOtpStore

    async def fail(self, identifier):
        raise RedisError(f"private cache error {identifier} {CODE}")

    monkeypatch.setattr(MemoryOtpStore, "check_rate_limit", fail)
    response = await client.post("/api/v1/auth/otp/request", json={"identifier": EMAIL})
    assert response.status_code == 503
    failed = [e for e in events(caplog) if e["auth_event"] == "otp_request_failed"]
    assert failed[0]["reason"] == "storage_unavailable"
    assert EMAIL not in caplog.text and CODE not in caplog.text


async def test_commit_failure_after_valid_code_is_not_logged_as_success(client, db, caplog):
    from sqlalchemy import text

    await client.post("/api/v1/auth/otp/request", json={"identifier": EMAIL})
    await db.execute(
        text(
            "CREATE OR REPLACE FUNCTION test_otp_fail_session() RETURNS trigger LANGUAGE plpgsql AS $$ "
            "BEGIN RAISE EXCEPTION 'synthetic private login-audit@example.com 842617'; END; $$"
        )
    )
    await db.execute(
        text(
            "CREATE TRIGGER test_otp_fail_session BEFORE INSERT ON refresh_tokens "
            "FOR EACH ROW EXECUTE FUNCTION test_otp_fail_session()"
        )
    )
    await db.commit()
    caplog.clear()
    try:
        response = await client.post(
            "/api/v1/auth/otp/verify",
            json={"identifier": EMAIL, "code": CODE, "device_id": "audit-device-1234"},
        )
        assert response.status_code == 503
        logged = events(caplog)
        assert any(e["auth_event"] == "otp_verified" for e in logged)
        assert any(
            e["auth_event"] == "otp_verify_failed" and e["reason"] == "storage_unavailable" for e in logged
        )
        assert not any(e["auth_event"] == "login_succeeded" for e in logged)
        assert EMAIL not in caplog.text and CODE not in caplog.text
        user = await db.scalar(select(User).where(User.email == EMAIL))
        assert user.status == "pending" and user.email_verified is False
    finally:
        await db.execute(text("DROP TRIGGER test_otp_fail_session ON refresh_tokens"))
        await db.execute(text("DROP FUNCTION test_otp_fail_session()"))
        await db.commit()
