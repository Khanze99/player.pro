import json
import os
import time
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from prometheus_client import generate_latest
from redis import Redis
from redis.asyncio import Redis as AsyncRedis

from app.config import settings
from app.core import task_metrics
from app.main import app
from app.models.metric import DailyMetric
from app.models.wellness import WellnessEntry
from app.services import telemetry_service as metrics
from tests.conftest import register_user
from tests.test_authz import WELLNESS, build_org


@pytest.fixture
async def store(monkeypatch):
    url = os.getenv("TEST_TELEMETRY_REDIS_URL")
    if not url:
        pytest.skip("Set TEST_TELEMETRY_REDIS_URL to run real Redis checks")
    prefix = f"test:{uuid.uuid4()}:"
    monkeypatch.setattr(metrics, "ACTIVE", prefix + "active")
    monkeypatch.setattr(metrics, "PREFIX", prefix)
    monkeypatch.setattr(task_metrics, "PREFIX", prefix)
    async with AsyncRedis.from_url(url) as client:
        monkeypatch.setattr(metrics, "_store", client)
        with Redis.from_url(url) as sync:
            monkeypatch.setattr(task_metrics, "_client", lambda: sync)
            try:
                yield client
            finally:
                await client.delete(
                    metrics.ACTIVE, *[prefix + k for k in metrics.HEARTBEATS + metrics.EVENTS]
                )


async def test_authentication_and_no_raw_client_details(client):
    url = "/api/v1/telemetry/events"
    assert (await client.get("/metrics")).status_code == 404
    event = {"platform": "pwa", "event": "active"}
    assert (await client.post(url, json=event)).status_code == 401
    user = await register_user(client, "metrics@example.com")
    for extra in [{"platform": "hidden"}, {"event": "123"}, {"email": "invalid"}, {"stack": "secret"}]:
        response = await client.post(url, json={**event, **extra}, headers=user["headers"])
        assert response.status_code == 422


@pytest.fixture
async def monitored_client():
    instrumented = app if settings.metrics_port else metrics.ApiMetrics(app)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=instrumented), base_url="http://test"
    ) as client:
        yield client


async def test_staff_report_counts_viewer_and_successful_submission(client, monitored_client, store):
    org = await build_org(client)
    athlete = org["athlete1"]
    url = f"/api/v1/wellness/athletes/{athlete['user_id']}"
    assert (await monitored_client.get(url, headers=org["outsider"]["headers"])).status_code == 403
    assert await store.zcard(metrics.ACTIVE) == 0
    assert (await monitored_client.get(url, headers=org["coach"]["headers"])).status_code == 200
    assert await store.zrange(metrics.ACTIVE, 0, -1) == [
        metrics._member(uuid.UUID(org["coach"]["user_id"])).encode()
    ]
    response = await monitored_client.post("/api/v1/wellness", json=WELLNESS, headers=athlete["headers"])
    assert response.status_code == 201
    assert await store.zcard(metrics.ACTIVE) == 2


@pytest.mark.parametrize("email", ["active@example.com", "review-test@player-pro.ru", "store@player-pro.ru"])
async def test_unique_active_windows_and_exclusions(monitored_client, store, monkeypatch, email):
    client = monitored_client
    user = await register_user(client, email)
    monkeypatch.setattr(settings, "review_login_identifiers", "store@player-pro.ru")
    for path in ("/auth/me", "/notifications/unread-count", "/notifications"):
        assert (await client.get("/api/v1" + path, headers=user["headers"])).status_code == 200
    assert (await client.get("/api/v1/wellness/me")).status_code == 401
    assert (await client.post("/api/v1/wellness", json={}, headers=user["headers"])).status_code == 422
    for event in ("active", "render_error"):
        response = await client.post(
            "/api/v1/telemetry/events", headers=user["headers"], json={"event": event, "platform": "pwa"}
        )
        assert response.status_code == 204
    assert await store.zcard(metrics.ACTIVE) == 0
    demo = await register_user(client, "test@demo.playerpro.local")
    assert (await client.get("/api/v1/wellness/me", headers=demo["headers"])).status_code == 200
    assert await store.zcard(metrics.ACTIVE) == 0
    for path in ("/wellness/me", "/analytics/me/metrics"):
        assert (await client.get("/api/v1" + path, headers=user["headers"])).status_code == 200
    members = await store.zrange(metrics.ACTIVE, 0, -1)
    assert len(members) == 1 and str(user["user_id"]).encode() not in members[0]
    now = datetime.now(UTC)
    await store.zadd(
        metrics.ACTIVE,
        {
            "previous": metrics._start(now, 1) - 1,
            "monthly": metrics._start(now, 30),
            "expired": metrics._start(now, 30) - 1,
        },
    )
    await metrics.redis_snapshot(store, now)
    assert await store.zcard(metrics.ACTIVE) == 3
    assert [metrics.registry.get_sample_value("pp_active", {"period": p}) for p in ("dau", "wau", "mau")] == [
        1,
        2,
        3,
    ]
    assert (
        metrics._start(datetime(2026, 1, 1, 21, 0, tzinfo=UTC), 1)
        == datetime(2026, 1, 1, 21, 0, tzinfo=UTC).timestamp()
    )
    await metrics.forget_account(uuid.UUID(str(user["user_id"])))
    assert await store.zcard(metrics.ACTIVE) == 2


async def test_worker_schedule_and_actual_completion_are_separate(store):
    task_metrics.published(sender="app.tasks.lead_tasks.deliver")
    task_metrics.pulse("worker")
    task_metrics.completed(sender=SimpleNamespace(name="app.tasks.lead_tasks.deliver"), state="FAILURE")
    task_metrics.completed(
        sender=SimpleNamespace(name="app.tasks.analytics_tasks.recalc_all"),
        state="SUCCESS",
        retval={"skipped": True},
    )
    await metrics.redis_snapshot(store, datetime.now(UTC))
    for component in ("beat", "worker"):
        assert metrics.registry.get_sample_value("pp_heartbeat_age_seconds", {"component": component}) < 10
    assert metrics.registry.get_sample_value("pp_tasks", {"result": "failure"}) == 1
    assert await store.get(metrics.PREFIX + "nightly") is None
    assert await store.get(metrics.PREFIX + "processed") is None
    task_metrics.completed(sender=SimpleNamespace(name="app.tasks.lead_tasks.deliver"), state="SUCCESS")
    assert await store.get(metrics.PREFIX + "processed") is not None


async def test_stale_wellness(db, client):
    user = await register_user(client, "missing@example.com")
    now = datetime.now(UTC)
    athlete_id = uuid.UUID(str(user["user_id"]))
    db.add(
        WellnessEntry(
            athlete_id=athlete_id,
            date=now.date(),
            created_at=now - timedelta(minutes=6),
            energy=8,
            sleep_quality=9,
            mood=7,
            stress=3,
            soreness=3,
        )
    )
    await db.commit()
    await metrics.database_snapshot(now)
    assert metrics.registry.get_sample_value("pp_stale_readiness") == 1
    db.add(DailyMetric(athlete_id=athlete_id, date=now.date(), readiness=89))
    await db.commit()
    await metrics.database_snapshot(now)
    assert metrics.registry.get_sample_value("pp_stale_readiness") == 0


async def test_no_sensitive_values_in_metrics_or_logs(monkeypatch):
    monkeypatch.setattr(settings, "otel_logs_endpoint", "http://collector/v1/logs")
    metrics._logs.clear()
    app = FastAPI()
    app.add_middleware(metrics.ApiMetrics)

    @app.get("/api/v1/example/{identifier}")
    async def broken(identifier: str):
        raise ValueError("private-message")

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as client:
        response = await client.get("/api/v1/example/private-id?q=private-query")
    assert response.status_code == 500
    metrics.update_window(time.monotonic())
    assert metrics.registry.get_sample_value("pp_api", {"stat": "5xx"}) >= 1
    received = []

    def export(request):
        received.append(json.loads(request.content))
        return httpx.Response(200)

    async with httpx.AsyncClient(transport=httpx.MockTransport(export)) as client:
        await metrics.send_logs(client)
    assert "private-" not in json.dumps(received) + generate_latest(metrics.registry).decode()
    assert "ValueError" in json.dumps(received) and "/example/{identifier}" in json.dumps(received)


async def test_error_export_failure_does_not_break_requests(monkeypatch):
    monkeypatch.setattr(settings, "otel_logs_endpoint", "http://collector/v1/logs")
    metrics._logs.clear()
    before = metrics.registry.get_sample_value("pp_logs_dropped_total")
    metrics.record_error("web", "js_error")

    def offline(request):
        raise httpx.ConnectError("collector unavailable")

    async with httpx.AsyncClient(transport=httpx.MockTransport(offline)) as client:
        await metrics.send_logs(client)
    assert not metrics._logs
    assert metrics.registry.get_sample_value("pp_logs_dropped_total") == before + 1


async def test_private_exporter_lifecycle(store, monkeypatch, unused_tcp_port, monitored_client):
    import asyncio

    org = await build_org(monitored_client)
    assert await store.zcard(metrics.ACTIVE) == 0
    squad = f"/api/v1/dashboard/teams/{org['team_id']}/squad-status"
    for _ in range(2):
        response = await monitored_client.get(squad, headers=org["coach"]["headers"])
        assert response.status_code == 200

    url = os.environ["TEST_TELEMETRY_REDIS_URL"]
    monkeypatch.setattr(settings, "metrics_port", unused_tcp_port)
    monkeypatch.setattr(settings, "metrics_host", "127.0.0.1")
    monkeypatch.setattr(settings, "redis_url", url)
    monkeypatch.setattr(settings, "celery_broker_url", url)
    monkeypatch.setattr(settings, "otel_logs_endpoint", "")
    started = time.monotonic()
    async with app.router.lifespan_context(app):
        async with asyncio.timeout(6):
            while metrics._last_poll < started:
                await asyncio.sleep(0.05)
        async with httpx.AsyncClient(trust_env=False) as client:
            response = await client.get(f"http://127.0.0.1:{unused_tcp_port}/metrics")
            assert response.status_code == 200
            for period in ("dau", "wau", "mau"):
                assert f'pp_active{{period="{period}"}} 1.0\n' in response.text
            for dep in ("postgres", "redis", "broker"):
                assert f'pp_up{{component="{dep}"}} 1.0' in response.text
            assert "pp_poll_age_seconds" in response.text
    assert metrics._store is None


def test_container_snapshot_stale_and_missing(tmp_path):
    path = tmp_path / "containers.json"
    snapshot = {"timestamp": time.time(), "services": {"worker": {"running": 1, "restarts": 2}}}
    path.write_text(json.dumps(snapshot))
    metrics.read_containers(path)
    labels = {"container_name": "worker", "stat": "restarts"}
    assert metrics.registry.get_sample_value("pp_container", labels) == 2
    snapshot["timestamp"] -= 300
    path.write_text(json.dumps(snapshot))
    metrics.read_containers(path)
    assert metrics.registry.get_sample_value("pp_container", labels) is None
    metrics.read_containers(tmp_path / "absent")
    assert metrics.registry.get_sample_value("pp_container_age_seconds") == -1
