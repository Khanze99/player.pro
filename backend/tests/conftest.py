"""Тесты бьют в реальную PostgreSQL (playerpro_test), БД не мокируется."""

import os

os.environ["OTP_STORE"] = "memory"
os.environ["NIGHTLY_RECALC_ENABLED"] = "false"
os.environ["DEBUG"] = "true"
# Каналы доставки OTP — только лог: с боевым SMTP из локального .env тесты
# уходили бы письмами на выдуманные адреса и падали по таймауту Postbox
os.environ["OTP_EMAIL_CHANNEL"] = "log"
os.environ["OTP_PHONE_CHANNEL"] = "log"
os.environ["LEAD_TELEGRAM_BOT_TOKEN"] = ""
os.environ["LEAD_TELEGRAM_CHAT_ID"] = ""
os.environ["LEAD_NOTIFY_EMAIL"] = ""

# Фича-флаги фиксируем: иначе локальный .env протекал бы в тесты и они
# начинали бы зависеть от того, что разработчик включил у себя
os.environ["FEATURE_CYCLE_ENABLED"] = "false"
os.environ["FEATURE_NUTRITION_ENABLED"] = "false"
# Celery через настоящий eager-протокол: .delay() исполняет задачу синхронно, брокер
# и backend — in-memory (Redis для тестов не поднимается). Пересчёт внутри задачи всё
# равно бьёт в реальную playerpro_test через мост sync→async (app/tasks/runtime.py).
os.environ["CELERY_TASK_ALWAYS_EAGER"] = "true"
os.environ["CELERY_BROKER_URL"] = "memory://"
os.environ["CELERY_RESULT_BACKEND"] = "cache+memory://"
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://playerpro:playerpro@localhost:5433/playerpro_test"
)

import asyncio  # noqa: E402

import asyncpg  # noqa: E402
import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

import app.core.otp as otp_module  # noqa: E402
import app.models  # noqa: E402, F401 — регистрация моделей в metadata
from app.config import settings  # noqa: E402
from app.database import AsyncSessionLocal, Base, engine  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402


def _admin_dsn() -> str:
    return os.environ["DATABASE_URL"].replace("+asyncpg", "").rsplit("/", 1)[0] + "/postgres"


def pytest_configure(config):
    async def ensure_test_db() -> None:
        conn = await asyncpg.connect(_admin_dsn())
        try:
            exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = 'playerpro_test'")
            if not exists:
                await conn.execute("CREATE DATABASE playerpro_test")
        finally:
            await conn.close()

    asyncio.run(ensure_test_db())


@pytest.fixture(scope="session", autouse=True)
def _celery_async_runtime():
    """Поток+event loop моста Celery живут всю сессию; гасим их в самом конце."""
    yield
    from app.tasks import runtime

    runtime.shutdown()


@pytest.fixture(autouse=True)
async def _fresh_state():
    otp_module._store = None  # сброс in-memory OTP и rate-limit между тестами
    from app.core.public_requests import reset_public_limits

    reset_public_limits()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    # Справочник метрик футбола — в проде/на стенде сидится data-миграцией
    # (alembic/versions/20261105_2019_season_player_stats.py), а тут схема
    # поднимается через create_all, не через Alembic — сеем отдельно.
    from app.services.season_stats_service import seed_football_catalog

    async with AsyncSessionLocal() as session:
        await seed_football_catalog(session)
    yield
    await engine.dispose()  # пул соединений не должен пережить event loop теста


@pytest.fixture
async def client():
    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture
async def db():
    async with AsyncSessionLocal() as session:
        yield session


async def register_user(client: AsyncClient, identifier: str, device_id: str = "test-device-0001") -> dict:
    """OTP-флоу целиком + юридический гейт согласий; возвращает
    {"access", "refresh", "user_id", "headers"}.

    Большинству тестов нужен полностью прошедший онбординг пользователь —
    require_consented (docs/plan-onboarding-consent.md) иначе блокирует все
    эндпоинты кроме auth/consent. Сценарии «согласие не дано» — отдельные
    тесты самого гейта, не через этот фикстурный хелпер.
    """
    resp = await client.post("/api/v1/auth/otp/request", json={"identifier": identifier})
    assert resp.status_code == 200, resp.text
    code = resp.json()["debug_code"]
    resp = await client.post(
        "/api/v1/auth/otp/verify",
        json={"identifier": identifier, "code": code, "device_id": device_id},
    )
    assert resp.status_code == 200, resp.text
    tokens = resp.json()
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    for kind in ("terms", "health_data"):
        resp = await client.put(
            "/api/v1/consents/policy",
            json={
                "kind": kind,
                "granted": True,
                "policy_version": settings.terms_policy_version
                if kind == "terms"
                else settings.health_consent_policy_version,
            },
            headers=headers,
        )
        assert resp.status_code == 200, resp.text
    me = await client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200, me.text
    return {
        "access": tokens["access_token"],
        "refresh": tokens["refresh_token"],
        "user_id": me.json()["id"],
        "headers": headers,
    }
