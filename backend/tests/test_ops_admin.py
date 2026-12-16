"""System root is independent from club users; real PostgreSQL and Celery eager."""

import base64
import hashlib
import json
import re
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from itsdangerous import TimestampSigner
from pydantic import SecretStr, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.admin.application import mount_admin
from app.admin.auth import COOKIE_NAME
from app.admin.views import METADATA_VIEWS
from app.config import settings
from app.core.otp import get_otp_store
from app.core.security import create_access_token, hash_token
from app.database import AsyncSessionLocal
from app.models.audit import AuditLog
from app.models.invitation import Invitation
from app.models.lead import LeadRequest
from app.models.metric import DailyMetric
from app.models.system_admin import SystemAdmin, SystemAdminSession
from app.models.user import RefreshToken, User
from app.models.wellness import WellnessEntry
from app.schemas.ops_admin import OpsLoginIn, SystemPasswordIn
from app.services import ops_admin_service as service
from tests.test_authz import build_org

PASSWORD = SecretStr("Synthetic-root-password-42!")


@pytest.fixture
async def console(client, db):
    org = await build_org(client)
    await service.set_root_password(db, SystemPasswordIn(password=PASSWORD))
    app = FastAPI()
    admin = mount_admin(app)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as browser:
        yield org, browser, admin


async def _csrf(browser):
    response = await browser.get("/admin/login")
    assert response.status_code == 200, response.text
    match = re.search(r'name="csrf" value="([^"]+)"', response.text)
    assert match, response.text
    return match.group(1)


async def _login(console, password=PASSWORD):
    _, browser, _ = console
    csrf = await _csrf(browser)
    response = await browser.post(
        "/admin/login", data={"csrf": csrf, "username": "root", "password": password.get_secret_value()}
    )
    assert response.status_code == 303, response.text
    return json.loads(base64.b64decode(browser.cookies.get(COOKIE_NAME).split(".")[0]))


async def _org_id(db, org):
    return str((await db.get(User, uuid.UUID(org["admin"]["user_id"]))).org_id)


async def _audit_count(db, action):
    return await db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == action))


async def test_console_always_mounted_but_requires_login(client):
    response = await client.get("/admin/")
    assert response.status_code == 303
    assert response.headers["location"] == "/admin/login"
    assert (await client.get("/admin/login")).status_code == 200


async def test_mount_does_not_change_product_session_factory(console):
    from app.database import AsyncSessionLocal

    assert AsyncSessionLocal.kw.get("autoflush", True) is True
    assert console[2].session_maker is not AsyncSessionLocal


async def test_root_has_no_product_user_and_no_default_password(client, db):
    app = FastAPI()
    mount_admin(app)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as browser:
        csrf = await _csrf(browser)
        failed = await browser.post(
            "/admin/login", data={"csrf": csrf, "username": "root", "password": PASSWORD.get_secret_value()}
        )
        assert failed.status_code == 400
        root = await service.set_root_password(db, SystemPasswordIn(password=PASSWORD))
        assert await db.scalar(select(func.count()).select_from(User)) == 0
        assert root.password_hash.startswith("$argon2id$")
        assert PASSWORD.get_secret_value() not in root.password_hash
        response = await client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {create_access_token(root.id)}"}
        )
        assert response.status_code == 401
        await _login((None, browser, None))
        assert (await browser.get("/admin/")).status_code == 200
        assert await db.scalar(select(func.count()).select_from(RefreshToken)) == 0


@pytest.mark.parametrize("who", ["admin", "coach", "medic", "athlete1", "outsider"])
async def test_product_accounts_jwt_and_valid_otp_cannot_open_console(console, who):
    org, browser, _ = console
    response = await browser.get("/admin/user/list", headers=org[who]["headers"])
    assert response.status_code == 303
    email = {
        "admin": "admin@org.com",
        "coach": "coach@org.com",
        "medic": "medic@org.com",
        "athlete1": "a1@org.com",
        "outsider": "outsider@other.com",
    }[who]
    csrf = await _csrf(browser)
    await get_otp_store().save_challenge(email, "123456")
    response = await browser.post("/admin/login", data={"csrf": csrf, "email": email, "code": "123456"})
    assert response.status_code == 422
    response = await browser.post(
        "/admin/login", data={"csrf": csrf, "username": email, "password": PASSWORD.get_secret_value()}
    )
    assert response.status_code == 400
    assert (await browser.get("/admin/")).status_code == 303


async def test_legacy_otp_cookie_is_invalid_even_with_current_signing_key(console):
    _, browser, _ = console
    old_secret = hashlib.sha256((settings.secret_key + ":technical-admin").encode()).hexdigest()
    payload = base64.b64encode(
        json.dumps({"token_hash": "a" * 64, "expires_at": int(datetime.now(UTC).timestamp()) + 900}).encode()
    )
    cookie = TimestampSigner(old_secret).sign(payload).decode()
    assert (await browser.get("/admin/", headers={"Cookie": f"{COOKIE_NAME}={cookie}"})).status_code == 303


async def test_csrf_origin_and_body_limit(console):
    _, browser, _ = console
    csrf = await _csrf(browser)
    data = {"username": "root", "password": PASSWORD.get_secret_value()}
    for value in (None, "wrong"):
        assert (await browser.post("/admin/login", data=data | {"csrf": value or ""})).status_code == 403
    for origin in ("https://evil.example", "null"):
        assert (
            await browser.post("/admin/login", headers={"Origin": origin}, data=data | {"csrf": csrf})
        ).status_code == 403
    assert (await browser.post("/admin/login", content=b"x" * (16 * 1024 + 1))).status_code == 413


async def test_wrong_password_is_not_echoed_and_login_is_rate_limited(console, monkeypatch):
    _, browser, _ = console
    monkeypatch.setattr(settings, "public_requests_per_hour", 1)
    csrf = await _csrf(browser)
    response = await browser.post(
        "/admin/login", data={"csrf": csrf, "username": "root", "password": "Wrong-password-not-in-response"}
    )
    assert response.status_code == 400
    assert "Wrong-password-not-in-response" not in response.text
    assert "Код из письма" not in response.text and "Отправить код" not in response.text
    assert (
        await browser.post(
            "/admin/login", data={"csrf": csrf, "username": "root", "password": PASSWORD.get_secret_value()}
        )
    ).status_code == 429


async def test_login_cookie_lists_and_secret_exclusion(console, db):
    org, browser, _ = console
    session = await _login(console)
    assert set(session) == {"token", "expires_at", "csrf", "jobs"}
    assert session["expires_at"] - datetime.now(UTC).timestamp() <= 900
    token = await db.scalar(select(SystemAdminSession))
    assert token.token_hash == hash_token(session["token"]) and token.token_hash != session["token"]
    assert await _audit_count(db, "ops.login") == 1
    for identity in ("user", "organization", "team", "team-membership", "lead-request"):
        response = await browser.get(f"/admin/{identity}/list")
        assert response.status_code == 200, response.text
        assert response.headers["cache-control"] == "no-store, private"
        assert response.headers["referrer-policy"] == "same-origin"
    response = await browser.get(f"/admin/user/details/{org['admin']['user_id']}")
    assert response.status_code == 200
    for secret in ("token_hash", "birthdate", "password_hash", "avatar_path"):
        assert secret not in response.text
    for identity in ("system-admin", "system-admin-session", "refresh-token", "wellness-entry", "audit-log"):
        assert (await browser.get(f"/admin/{identity}/list")).status_code == 404
    records = list(await db.scalars(select(AuditLog).where(AuditLog.action.like("ops.%"))))
    assert all(row.actor_id is None and row.system_admin_id is not None for row in records)
    assert PASSWORD.get_secret_value() not in json.dumps([row.detail for row in records])


async def test_readonly_views_reject_direct_mutation_and_export(console):
    org, browser, _ = console
    session = await _login(console)
    for view in METADATA_VIEWS:
        assert not any((view.can_edit, view.can_create, view.can_delete, view.can_export))
    for path in ("/admin/user/create", f"/admin/user/edit/{org['athlete1']['user_id']}"):
        assert (await browser.get(path)).status_code == 403
        assert (await browser.post(path, data={"csrf": session["csrf"]})).status_code == 403
    assert (
        await browser.request("DELETE", "/admin/user/delete", data={"csrf": session["csrf"]})
    ).status_code == 403
    assert (await browser.get("/admin/user/export/csv")).status_code == 403
    assert (await browser.get("/admin/user/list?sortBy=avatar_path")).status_code == 422


@pytest.mark.parametrize("revocation", ["disabled", "expired", "password", "session"])
async def test_root_revocation_applies_on_next_request(console, db, revocation):
    _, browser, _ = console
    await _login(console)
    if revocation == "disabled":
        await service.disable_root(db)
    elif revocation == "password":
        await service.set_root_password(
            db, SystemPasswordIn(password=SecretStr("A-different-test-password!"))
        )
    else:
        token = await db.scalar(select(SystemAdminSession))
        if revocation == "expired":
            token.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        else:
            token.revoked = True
        await db.commit()
    assert (await browser.get("/admin/user/list")).status_code == 303


async def test_password_rotation_preserves_single_account_and_invalidates_old_password(console, db):
    _, browser, _ = console
    root = await db.scalar(select(SystemAdmin))
    old_id = root.id
    count_users = await db.scalar(select(func.count()).select_from(User))
    new_password = SecretStr("New-synthetic-root-password!")
    await service.set_root_password(db, SystemPasswordIn(password=new_password))
    assert await db.scalar(select(func.count()).select_from(SystemAdmin)) == 1
    assert root.id == old_id
    assert await db.scalar(select(func.count()).select_from(User)) == count_users
    csrf = await _csrf(browser)
    assert (
        await browser.post(
            "/admin/login", data={"csrf": csrf, "username": "root", "password": PASSWORD.get_secret_value()}
        )
    ).status_code == 400
    await _login(console, new_password)


@pytest.mark.parametrize("revocation", ["password", "disabled"])
async def test_login_rechecks_root_changed_by_another_session(db, revocation):
    root = await service.set_root_password(db, SystemPasswordIn(password=PASSWORD))
    old_hash = root.password_hash
    async with AsyncSessionLocal() as other:
        if revocation == "password":
            await service.set_root_password(
                other, SystemPasswordIn(password=SecretStr("A-different-test-password!"))
            )
        else:
            await service.disable_root(other)
    # The login session still holds a stale ORM instance (expire_on_commit=False).
    assert root.password_hash == old_hash and root.is_active
    with pytest.raises(HTTPException) as error:
        await service.login(db, OpsLoginIn(username="root", password=PASSWORD))
    assert error.value.status_code == 400
    assert await db.scalar(select(func.count()).select_from(SystemAdminSession)) == 0


async def test_logout_get_is_readonly_post_revokes_cookie_replay(console, db):
    _, browser, _ = console
    session = await _login(console)
    cookie = browser.cookies.get(COOKIE_NAME)
    assert (await browser.get("/admin/logout")).status_code == 200
    assert (await browser.get("/admin/")).status_code == 200
    assert (await browser.post("/admin/logout", data={})).status_code == 403
    assert (await browser.post("/admin/logout", data={"csrf": session["csrf"]})).status_code == 303
    assert await _audit_count(db, "ops.logout") == 1
    browser.cookies.clear()
    assert (await browser.get("/admin/", headers={"Cookie": f"{COOKIE_NAME}={cookie}"})).status_code == 303


async def test_invite_root_sender_and_acceptance_without_impersonation(console, client, db):
    org, browser, _ = console
    session = await _login(console)
    data = {
        "intent": "invite",
        "identifier": "outsider@other.com",
        "org_id": await _org_id(db, org),
        "team_id": org["team_id"],
        "team_role": "athlete",
    }
    assert (await browser.post("/admin/operations", data=data)).status_code == 403
    data["csrf"] = session["csrf"]
    assert (await browser.post("/admin/operations", data=data)).status_code == 422
    data["confirm"] = "yes"
    response = await browser.post("/admin/operations", data=data)
    assert response.status_code == 303, response.text
    incoming = await client.get("/api/v1/organizations/invites/me", headers=org["outsider"]["headers"])
    assert incoming.status_code == 200, incoming.text
    item = incoming.json()["items"][0]
    root = await db.scalar(select(SystemAdmin))
    assert item["invited_by"] == {"id": str(root.id), "name": "Системный администратор PlayerPro"}
    invitation = await db.get(Invitation, uuid.UUID(item["id"]))
    assert invitation.invited_by is None and invitation.invited_by_system_admin_id == root.id
    response = await client.post(
        f"/api/v1/organizations/invites/{item['id']}/accept", headers=org["outsider"]["headers"]
    )
    assert response.status_code == 200, response.text
    audit = await db.scalar(select(AuditLog).where(AuditLog.action == "ops.invite"))
    assert audit.actor_id is None and audit.system_admin_id == root.id
    assert "outsider" not in str(audit.detail)


async def test_disabling_root_invalidates_pending_invitation(console, client, db):
    org, browser, _ = console
    session = await _login(console)
    response = await browser.post(
        "/admin/operations",
        data={
            "csrf": session["csrf"],
            "confirm": "yes",
            "intent": "invite",
            "identifier": "outsider@other.com",
            "org_id": await _org_id(db, org),
            "team_id": org["team_id"],
            "team_role": "athlete",
        },
    )
    assert response.status_code == 303
    invitation = await db.scalar(select(Invitation).where(Invitation.identifier == "outsider@other.com"))
    await service.disable_root(db)
    response = await client.post(
        f"/api/v1/organizations/invites/{invitation.id}/accept", headers=org["outsider"]["headers"]
    )
    assert response.status_code == 409


async def test_selected_organization_must_match_invite_and_recalc_target(console, client, db):
    org, browser, _ = console
    other = await build_org(client, suffix="foreign")
    session = await _login(console)
    base = {"csrf": session["csrf"], "confirm": "yes", "org_id": await _org_id(db, org)}
    response = await browser.post(
        "/admin/operations",
        data=base
        | {
            "intent": "invite",
            "identifier": "new@example.test",
            "team_id": other["team_id"],
            "team_role": "athlete",
        },
    )
    assert response.status_code == 404
    assert await _audit_count(db, "ops.invite") == 0
    for scope, target in [("team", other["team_id"]), ("athlete", other["athlete1"]["user_id"])]:
        response = await browser.post(
            "/admin/operations",
            data=base
            | {"intent": "recalc", "scope": scope, "resource_id": target, "end_date": str(date.today())},
        )
        assert response.status_code == 404


@pytest.mark.parametrize("scope", ["athlete", "team"])
async def test_real_celery_recalc_and_session_owned_job_status(console, db, scope):
    org, browser, _ = console
    session = await _login(console)
    athlete_id = uuid.UUID(org["athlete1"]["user_id"])
    db.add(
        WellnessEntry(
            athlete_id=athlete_id, date=date.today(), mood=8, energy=8, sleep_quality=8, stress=2, soreness=2
        )
    )
    await db.commit()
    response = await browser.post(
        "/admin/operations",
        data={
            "intent": "recalc",
            "csrf": session["csrf"],
            "org_id": await _org_id(db, org),
            "scope": scope,
            "resource_id": str(athlete_id) if scope == "athlete" else org["team_id"],
            "end_date": str(date.today()),
            "confirm": "yes",
        },
    )
    assert response.status_code == 303, response.text
    status = await browser.get(response.headers["location"])
    assert status.status_code == 200 and "Завершено" in status.text, status.text
    metric = await db.scalar(select(DailyMetric).where(DailyMetric.athlete_id == athlete_id))
    assert metric is not None and metric.readiness is not None
    assert await _audit_count(db, "ops.recalc") == 1
    assert (await browser.get(f"/admin/jobs/{uuid.uuid4()}")).status_code == 404
    await _login(console)
    assert (await browser.get(response.headers["location"])).status_code == 404


async def test_future_recalc_rejected_and_get_never_dispatches(console, db):
    org, browser, _ = console
    session = await _login(console)
    assert (await browser.get("/admin/operations?intent=recalc&confirm=yes")).status_code == 200
    assert await _audit_count(db, "ops.recalc") == 0
    assert (
        await browser.post(
            "/admin/operations",
            data={
                "csrf": session["csrf"],
                "intent": "recalc",
                "scope": "team",
                "resource_id": org["team_id"],
                "org_id": await _org_id(db, org),
                "end_date": str(date.today() + timedelta(days=1)),
                "confirm": "yes",
            },
        )
    ).status_code == 422


async def test_html_escapes_user_and_lead_content(console, db):
    org, browser, _ = console
    await _login(console)
    user = await db.get(User, uuid.UUID(org["athlete1"]["user_id"]))
    user.last_name = "<script>alert('name')</script>"
    lead = LeadRequest(
        id=uuid.uuid4(),
        name="Demo",
        organization="Demo",
        contact="demo@example.test",
        role="coach",
        message="<script>alert('lead')</script>",
        consent_version="test",
    )
    db.add(lead)
    await db.commit()
    for path in (f"/admin/user/details/{user.id}", f"/admin/lead-request/details/{lead.id}"):
        response = await browser.get(path)
        assert response.status_code == 200
        assert "<script>alert(" not in response.text and "&lt;script&gt;" in response.text


@pytest.mark.parametrize(
    ("origin", "peer", "forwarded", "expected"),
    [
        ("https://player-pro.ru", "127.0.0.1", None, 200),
        ("https://app.player-pro.ru", "127.0.0.1", None, 404),
        ("http://player-pro.ru", "127.0.0.1", "https", 400),
        ("http://player-pro.ru", "172.20.0.4", "https", 200),
    ],
)
async def test_production_https_secure_cookie_and_trusted_proxy(
    console, monkeypatch, origin, peer, forwarded, expected
):
    monkeypatch.setattr(settings, "debug", False)
    monkeypatch.setattr(settings, "secret_key", "synthetic-test-secret-for-console-12345")
    monkeypatch.setattr(settings, "public_trusted_proxy_cidrs", "172.20.0.4/32")
    app = FastAPI()
    mount_admin(app)
    async with AsyncClient(
        transport=ASGITransport(app=app, client=(peer, 12345)), base_url=origin
    ) as browser:
        response = await browser.get(
            "/admin/login", headers={"X-Forwarded-Proto": forwarded} if forwarded else {}
        )
        assert response.status_code == expected
        if expected == 200:
            cookie = response.headers["set-cookie"].lower()
            assert all(value in cookie for value in ("secure", "httponly", "samesite=strict", "path=/admin"))


async def test_production_login_needs_neither_smtp_nor_product_account(console, monkeypatch):
    monkeypatch.setattr(settings, "debug", False)
    monkeypatch.setattr(settings, "otp_email_channel", "log")
    monkeypatch.setattr(settings, "secret_key", "synthetic-test-secret-for-console-12345")
    app = FastAPI()
    mount_admin(app)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="https://player-pro.ru") as browser:
        csrf = await _csrf(browser)
        response = await browser.post(
            "/admin/login",
            headers={"Origin": "https://player-pro.ru"},
            data={"csrf": csrf, "username": "root", "password": PASSWORD.get_secret_value()},
        )
        assert response.status_code == 303
        assert (await browser.get("/admin/")).status_code == 200


async def test_system_root_singleton_and_password_policy(db):
    for password in ("short", "x" * 129, " " * 16):
        with pytest.raises(ValidationError):
            SystemPasswordIn(password=SecretStr(password))
    await service.set_root_password(db, SystemPasswordIn(password=PASSWORD))
    db.add(SystemAdmin(username="another", password_hash="invalid"))
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()
    db.add(SystemAdmin(username="root", password_hash="invalid"))
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()


async def test_root_argv_does_not_accept_password_and_getpass_is_interactive_only(monkeypatch):
    from scripts.manage_system_admin import read_password

    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    with pytest.raises(SystemExit, match="интерактивный"):
        read_password()


async def test_root_athlete_avatar(console, db, tmp_path, monkeypatch):
    from tests.test_profile import _png

    monkeypatch.setattr(settings, "media_dir", str(tmp_path))
    org, browser, _ = console
    uid = org["athlete1"]["user_id"]
    url = "/admin/athlete-avatar"
    session = await _login(console)
    page = await browser.get(f"/admin/user/details/{uid}")
    assert url in page.text and session["csrf"] in page.text
    data = {"athlete_id": uid, "org_id": await _org_id(db, org), "confirm": "yes"}
    files = {"file": ("profile.png", _png() + bytes(20000), "image/png")}
    assert (await browser.post(url, data=data, files=files)).status_code == 403
    data["csrf"] = session["csrf"]
    for change, code in [
        ({"org_id": str(uuid.uuid4())}, 404),
        ({"athlete_id": org["coach"]["user_id"]}, 404),
        ({"confirm": "no"}, 422),
    ]:
        assert (await browser.post(url, data=data | change, files=files)).status_code == code
    result = await browser.post(url, data=data, files=files)
    assert result.status_code == 303, result.text
    assert result.headers["location"] == f"/admin/user/details/{uid}?uploaded=1"
    log = await db.scalar(select(AuditLog).where(AuditLog.action == "profile.avatar.set"))
    assert log.actor_id is None and log.system_admin_id is not None and log.resource_id == uid
    assert (await db.get(User, uuid.UUID(uid))).avatar_path
