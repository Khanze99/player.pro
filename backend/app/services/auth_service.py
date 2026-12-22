"""Аутентификация: OTP → access-JWT + refresh-токен (раздел 5 ТЗ).

PIN — локальный код устройства, сервер про него не знает.
"""

import re
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from redis.exceptions import RedisError
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth_events import AuthAttempt, OtpOperation, identifier_log_key
from app.core.otp import OtpStore
from app.core.security import create_access_token, generate_otp_code, generate_refresh_token, hash_token
from app.models.enums import PolicyConsentKind, UserStatus
from app.models.team import Team, TeamMembership
from app.models.user import RefreshToken, User
from app.schemas.auth import MeOut
from app.schemas.team import MembershipOut
from app.services import avatar_service, policy_consent_service
from app.services.notify_service import NotifyError, get_notifier

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_RE = re.compile(r"^\+?\d{10,15}$")


def _strip_mailto_link(value: str) -> str:
    """Разворачивает mailto-ссылку в чистый адрес.

    Если почту не набрали вручную, а скопировали саму ссылку из письма, в поле
    попадает `<mailto:ivan@example.com?subject=...>` или `mailto:ivan@example.com`
    вместо `ivan@example.com` — такое значение не матчится с реальной почтой
    пользователя при входе/консюме приглашения.
    """
    stripped = value.strip("<>")
    if stripped.startswith("mailto:"):
        stripped = stripped[len("mailto:") :]
    return stripped.split("?", 1)[0]


def normalize_identifier(
    identifier: str, *, invalid_detail: str = "Укажите корректный телефон или email"
) -> tuple[str, str]:
    """Возвращает ("email"|"phone", нормализованное значение) или бросает 422."""
    value = _strip_mailto_link(identifier.strip().lower())
    if _EMAIL_RE.match(value):
        return "email", value
    phone = re.sub(r"[\s\-()]", "", value)
    if _PHONE_RE.match(phone):
        return "phone", phone
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail=invalid_detail,
    )


async def _find_user(db: AsyncSession, kind: str, value: str) -> User | None:
    column = User.email if kind == "email" else User.phone
    row = await db.execute(select(User).where(column == value))
    return row.scalar_one_or_none()


def _ensure_not_deleted(user: User) -> None:
    """Защита в глубину: у надгробия phone/email стёрты, и `_find_user` его не найдёт.
    Но если строка всё же нашлась, verify_otp не должен «воскресить» её в active."""
    if user.status == UserStatus.deleted:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Сначала запросите код")


def _is_review_login(value: str) -> bool:
    """Значения проверены и нормализованы при старте (Settings._check_review_login):
    опечатка в .env роняет запуск, а не вход всех пользователей."""
    return bool(settings.review_otp_code) and value in settings.review_logins


@dataclass(frozen=True)
class _OtpIdentity:
    kind: str
    value: str = field(repr=False)
    attempt: AuthAttempt


def _otp_identity(identifier: str, operation: OtpOperation) -> _OtpIdentity:
    try:
        kind, value = normalize_identifier(
            identifier, invalid_detail="Укажите корректный адрес электронной почты"
        )
    except HTTPException:
        AuthAttempt(operation).emit(f"otp_{operation}_rejected", "invalid_identifier")
        raise
    channel = (
        "review"
        if _is_review_login(value)
        else (settings.otp_email_channel if kind == "email" else settings.otp_phone_channel)
    )
    if channel not in {"email", "sms", "log", "review"}:
        channel = "unknown"
    return _OtpIdentity(kind, value, AuthAttempt(operation, identifier_log_key(value), kind, channel))


@asynccontextmanager
async def _observe_otp(attempt: AuthAttempt) -> AsyncIterator[None]:
    outcome, reason = "failed", "unexpected_error"
    attempt.emit(f"otp_{attempt.operation}_started")
    try:
        yield
        outcome = "completed"
    except HTTPException as exc:
        outcome = "rejected"
        reason = attempt.failure_reason or {429: "rate_limited", 403: "account_blocked"}.get(
            exc.status_code, "rejected"
        )
        raise
    except (SQLAlchemyError, RedisError):
        reason = "storage_unavailable"
        raise HTTPException(status_code=503, detail="Вход временно недоступен, попробуйте позже") from None
    finally:
        if outcome != "completed":
            attempt.emit(f"otp_{attempt.operation}_{outcome}", reason)


async def request_otp(db: AsyncSession, store: OtpStore, identifier: str) -> str | None:
    """Создаёт/находит пользователя, шлёт OTP. Возвращает код только в debug-режиме."""
    identity = _otp_identity(identifier, "request")
    async with _observe_otp(identity.attempt):
        return await _request_otp(db, store, identity)


async def _request_otp(db: AsyncSession, store: OtpStore, identity: _OtpIdentity) -> str | None:
    kind, value, attempt = identity.kind, identity.value, identity.attempt
    user = await _find_user(db, kind, value)
    attempt.user_id = user.id if user else None
    if not await store.check_rate_limit(value):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Слишком много запросов кода, попробуйте позже",
        )

    if user is None:
        user = User(**{kind: value})
        db.add(user)
        await db.commit()
    elif user.status == UserStatus.blocked:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Аккаунт заблокирован")
    attempt.user_id = user.id
    if user.status == UserStatus.deleted:
        attempt.failure_reason = "account_deleted"
    _ensure_not_deleted(user)
    attempt.emit("otp_requested")

    if _is_review_login(value):
        # Ревью-аккаунт для сторов и наших проверок: фиксированный код, без отправки.
        # TTL, лимит попыток и rate limit работают как обычно (docs/plan-legal-texts.md).
        await store.save_challenge(value, settings.review_otp_code)
        attempt.emit("otp_delivery_skipped", "review_account")
        return None

    code = generate_otp_code()
    await store.save_challenge(value, code)
    try:
        await get_notifier(kind).send_otp(value, code)
    except NotifyError as exc:
        attempt.failure_reason = "delivery_failed"
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Не удалось отправить код, попробуйте позже",
        ) from exc
    if attempt.channel == "log":
        attempt.emit("otp_delivery_skipped", "log_channel")
    else:
        attempt.emit(
            "otp_dispatch_accepted", "smtp_accepted" if attempt.channel == "email" else "transport_accepted"
        )
    return code if settings.debug else None


async def verify_otp(
    db: AsyncSession, store: OtpStore, identifier: str, code: str, device_id: str
) -> tuple[str, str, bool]:
    """Активирует пользователя, выдаёт (access, refresh, is_new_user).

    Refresh привязан к device_id. `is_new_user` — первый успешный вход в аккаунт:
    строка пользователя создаётся ещё на запросе кода, поэтому «новизну» определяет
    статус (`pending` до первой верификации), а не наличие записи в БД.
    """
    identity = _otp_identity(identifier, "verify")
    async with _observe_otp(identity.attempt):
        return await _verify_otp(db, store, identity, code, device_id)


async def _verify_otp(
    db: AsyncSession, store: OtpStore, identity: _OtpIdentity, code: str, device_id: str
) -> tuple[str, str, bool]:
    kind, value, attempt = identity.kind, identity.value, identity.attempt
    user = await _find_user(db, kind, value)
    attempt.user_id = user.id if user else None
    if not await store.verify(value, code):
        attempt.failure_reason = "invalid_or_expired_code"
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Неверный или истёкший код")

    attempt.emit("otp_verified")
    if user is None:
        attempt.failure_reason = "user_not_found"
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Сначала запросите код")
    if user.status == UserStatus.blocked:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Аккаунт заблокирован")
    if user.status == UserStatus.deleted:
        attempt.failure_reason = "account_deleted"
    _ensure_not_deleted(user)

    is_new_user = user.status != UserStatus.active
    user.status = UserStatus.active
    if kind == "email":
        user.email_verified = True
    else:
        user.phone_verified = True

    # Одно живое устройство = один refresh-токен: старые токены этого device_id отзываем
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.device_id == device_id)
        .values(revoked=True)
    )

    raw_refresh = generate_refresh_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            device_id=device_id,
            token_hash=hash_token(raw_refresh),
            expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days),
        )
    )

    # Первый вход завершает приглашение нового пользователя. Действующий аккаунт
    # принимает его явно в приложении, обычный логин не выдаёт доступ к его данным.
    from app.services import invitations_service  # локальный импорт — разрыв цикла auth↔invitations

    if is_new_user:
        await invitations_service.consume_for_user(db, user)

    await db.commit()

    access = create_access_token(user.id)
    attempt.emit("login_succeeded")
    return access, raw_refresh, is_new_user


async def _get_valid_refresh(db: AsyncSession, raw_token: str) -> RefreshToken:
    row = await db.execute(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token)))
    token = row.scalar_one_or_none()
    if token is None or token.revoked:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Недействительный refresh-токен")
    expires_at = token.expires_at if token.expires_at.tzinfo else token.expires_at.replace(tzinfo=UTC)
    if expires_at < datetime.now(UTC):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh-токен истёк")
    return token


async def refresh_access(db: AsyncSession, raw_token: str, device_id: str) -> str:
    token = await _get_valid_refresh(db, raw_token)
    if token.device_id != device_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Токен выдан другому устройству")

    user = await db.get(User, token.user_id)
    if user is None or user.status != UserStatus.active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Пользователь неактивен")

    token.last_used_at = datetime.now(UTC)
    await db.commit()
    return create_access_token(user.id)


async def logout(db: AsyncSession, raw_token: str) -> None:
    row = await db.execute(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token)))
    token = row.scalar_one_or_none()
    if token is not None:
        token.revoked = True
        await db.commit()


async def _my_memberships(db: AsyncSession, user_id: uuid.UUID) -> list[MembershipOut]:
    rows = await db.execute(
        select(TeamMembership.team_id, Team.name, TeamMembership.team_role)
        .join(Team, Team.id == TeamMembership.team_id)
        .where(TeamMembership.user_id == user_id)
        .order_by(Team.name)
    )
    return [
        MembershipOut(team_id=team_id, team_name=name, team_role=role) for team_id, name, role in rows.all()
    ]


async def build_me_out(db: AsyncSession, user: User) -> MeOut:
    """Профиль + статус юридического гейта — единый ответ для клиентского
    роутинга онбординга (docs/plan-onboarding-consent.md), без похода в
    /consents/policy отдельным запросом."""

    consent_status = await policy_consent_service.status_for(db, user.id)
    return MeOut(
        id=user.id,
        last_name=user.last_name,
        first_name=user.first_name,
        middle_name=user.middle_name,
        locale=user.locale,
        global_role=user.global_role,
        org_id=user.org_id,
        phone=user.phone,
        email=user.email,
        status=user.status,
        created_at=user.created_at,
        avatar_url=avatar_service.avatar_url(user.id, user.avatar_path),
        teams=await _my_memberships(db, user.id),
        terms_accepted=consent_status[PolicyConsentKind.terms].granted,
        health_consent_accepted=consent_status[PolicyConsentKind.health_data].granted,
    )
