"""Private Prometheus registry for a single API process. No free-form user data in exports."""

import asyncio
import hashlib
import hmac
import json
import logging
import math
import shutil
import time
from collections import Counter as Counts
from collections import deque
from collections.abc import AsyncIterator, Awaitable
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Lock
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx
from fastapi import FastAPI
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, start_http_server
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import and_, func, select, text
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import settings
from app.core.task_metrics import EVENTS, HEARTBEATS, PREFIX
from app.database import AsyncSessionLocal
from app.models.metric import DailyMetric
from app.models.user import User
from app.models.wellness import WellnessEntry

registry = CollectorRegistry()
ACTIVE = "pp:telemetry:last-active"
ZONE = ZoneInfo("Europe/Moscow")
requests = Counter("pp_requests", "Completed API requests", ["family", "status"], registry=registry)
latency = Histogram("pp_request_seconds", "API latency", ["family"], registry=registry)
error_window = Gauge("pp_error_events", "Errors in the last minute", ["source"], registry=registry)
errors = Counter("pp_errors", "Sanitized error events", ["source", "kind"], registry=registry)
dropped = Counter("pp_logs_dropped", "Log records dropped locally", registry=registry)
window = Gauge("pp_api", "API over the last minute", ["stat"], registry=registry)
up = Gauge("pp_up", "Dependency available", ["component"], registry=registry)
users = Gauge("pp_active", "Distinct accounts by Moscow calendar day", ["period"], registry=registry)
worker_age = Gauge(
    "pp_heartbeat_age_seconds", "Age of last successful signal", ["component"], registry=registry
)
tasks = Gauge("pp_tasks", "Celery events since Redis reset", ["result"], registry=registry)
queue = Gauge("pp_queue", "Ready tasks in the default queue", registry=registry)
missing = Gauge("pp_stale_readiness", "Recent surveys without a score after five minutes", registry=registry)
containers = Gauge("pp_container", "Docker service state", ["container_name", "stat"], registry=registry)
container_age = Gauge("pp_container_age_seconds", "Host snapshot age", registry=registry)
disk_used = Gauge("pp_disk_percent", "Used space on the API data volume", registry=registry)
slow_queries = Gauge("pp_slow_queries", "PostgreSQL queries running over one second", registry=registry)
poll_age = Gauge("pp_poll_age_seconds", "Time since last collection", registry=registry)
_last_poll = time.monotonic()
poll_age.set_function(lambda: time.monotonic() - _last_poll)
db_connections = Gauge("pp_db_connections", "PostgreSQL connections", registry=registry)
db_blocked = Gauge("pp_db_blocked", "PostgreSQL sessions waiting on locks", registry=registry)
redis_memory = Gauge("pp_redis_bytes", "Redis allocated bytes", registry=registry)
# Aggregate counters are uncapped. Only the percentile sample and log buffer are bounded.
_samples: deque[tuple[float, float]] = deque(maxlen=20000)
_seconds: deque[tuple[int, Counts]] = deque(maxlen=61)
_error_seconds: deque[tuple[int, Counts]] = deque(maxlen=61)
_error_lock = Lock()
_logs: deque[dict] = deque(maxlen=256)
_store: Redis | None = None


def record_error(source: str, kind: str, location: str = "") -> None:
    # All fields come from server constants, code locations or validated enums.
    errors.labels(source, kind).inc()
    with _error_lock:
        second = int(time.monotonic())
        if not _error_seconds or _error_seconds[-1][0] != second:
            _error_seconds.append((second, Counts()))
        _error_seconds[-1][1][source] += 1
        if settings.otel_logs_endpoint:
            _enqueue_error(source, kind, location)


def _enqueue_error(source: str, kind: str, location: str) -> None:
    if len(_logs) == _logs.maxlen:
        dropped.inc()
    _logs.append(
        {
            "timeUnixNano": str(time.time_ns()),
            "severityNumber": 17,
            "severityText": "ERROR",
            "body": {"stringValue": f"{source} {kind} {location}".strip()},
            "attributes": [
                {"key": "source", "value": {"stringValue": source}},
                {"key": "kind", "value": {"stringValue": kind}},
            ],
        }
    )


class SafeErrors(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        # Never format the log message or serialize its arguments.
        source = {"notify_service": "smtp", "voice_service": "voice"}.get(record.module, "api")
        if record.levelno >= logging.ERROR or source != "api":
            record_error(source, "logged", f"{record.module}:{record.lineno}")


async def send_logs(client: httpx.AsyncClient) -> None:
    if not _logs:
        return
    with _error_lock:
        batch = [_logs.popleft() for _ in range(min(64, len(_logs)))]
    try:
        response = await client.post(
            settings.otel_logs_endpoint, json={"resourceLogs": [{"scopeLogs": [{"logRecords": batch}]}]}
        )
        response.raise_for_status()
    except httpx.HTTPError:
        dropped.inc(len(batch))


# Matched API route templates. Keep periodic reads (notifications, invitations,
# appointment schedule refresh) out of the active-account definition.
ACTIVITY_ROUTES = {
    ("GET", "/api/v1/wellness/me"),
    ("GET", "/api/v1/wellness/athletes/{athlete_id}"),
    ("POST", "/api/v1/wellness"),
    ("POST", "/api/v1/rpe"),
    ("GET", "/api/v1/teams/{team_id}/members"),
    ("GET", "/api/v1/teams/{team_id}/athletes/{athlete_id}/diary"),
    ("GET", "/api/v1/dashboard/teams/{team_id}/squad-status"),
    ("GET", "/api/v1/dashboard/teams/{team_id}/summary"),
    ("GET", "/api/v1/analytics/me/metrics"),
    ("GET", "/api/v1/analytics/me/readiness-breakdown"),
    ("GET", "/api/v1/analytics/athletes/{athlete_id}/metrics"),
    ("GET", "/api/v1/analytics/athletes/{athlete_id}/readiness-breakdown"),
    ("GET", "/api/v1/analytics/athletes/{athlete_id}/wellness-history"),
    ("GET", "/api/v1/nutrition/me/day"),
    ("POST", "/api/v1/nutrition/me/entries"),
    ("POST", "/api/v1/workouts"),
    ("POST", "/api/v1/workout-sessions"),
    ("POST", "/api/v1/workout-sessions/{session_id}/finish"),
    ("POST", "/api/v1/events"),
    ("PUT", "/api/v1/events/{event_id}/attendance"),
    ("POST", "/api/v1/appointments/slots/{slot_id}/book"),
    ("POST", "/api/v1/appointments/schedule/slots"),
    ("POST", "/api/v1/availability/changes"),
    ("PUT", "/api/v1/availability"),
}


class ApiMetrics:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/api/v1/"):
            return await self.app(scope, receive, send)
        start = time.monotonic()
        status = 500
        failure = ""

        async def capture(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, capture)
        except Exception as exc:
            status = 500
            tb = exc.__traceback__
            while tb and tb.tb_next:
                tb = tb.tb_next
            if tb:
                failure = f"{type(exc).__name__} {tb.tb_frame.f_code.co_name}:{tb.tb_lineno}"
            raise
        finally:
            # Never use the actual path, query, payload, tokens or exception message.
            route = getattr(scope.get("route"), "path", "") or ""
            family = route.split("/")[3] if route.startswith("/api/v1/") else "unmatched"
            now = time.monotonic()
            elapsed = now - start
            requests.labels(family, f"{status // 100}xx").inc()
            latency.labels(family).observe(elapsed)
            if not _seconds or _seconds[-1][0] != int(now):
                _seconds.append((int(now), Counts()))
            _seconds[-1][1][status // 100] += 1
            _samples.append((now, elapsed))
            if status >= 500:
                record_error("api", "server", f"{status} {route} {failure}")
        if 200 <= status < 300 and (scope["method"], route) in ACTIVITY_ROUTES:
            actor_id = scope.get("state", {}).get("activity_actor_id")
            if actor_id is not None:
                await record_activity(actor_id)


def update_window(now: float) -> None:
    recent = Counts()
    with _error_lock:
        for second, by_source in _error_seconds:
            if second > int(now) - 60:
                recent.update(by_source)
    for source in ("api", "celery", "android", "ios", "pwa", "web", "smtp", "voice"):
        error_window.labels(source).set(recent[source])
    counts = Counts()
    for second, values in _seconds:
        if second > int(now) - 60:
            counts.update(values)
    total = counts.total()
    window.labels("rps").set(total / 60)
    window.labels("5xx").set(counts[5])
    window.labels("4xx").set(counts[4])
    window.labels("error_pct").set(100 * counts[5] / total if total else 0)
    durations = sorted(t for stamp, t in _samples if stamp > now - 60)
    for p in (50, 95, 99):
        value = durations[math.ceil(p * len(durations) / 100) - 1] if durations else 0
        window.labels(f"p{p}_ms").set(1000 * value)


def _member(user_id: UUID) -> str:
    return hmac.new(settings.secret_key.encode(), b"activity:v1:" + user_id.bytes, hashlib.sha256).hexdigest()


def _start(now: datetime, days: int) -> int:
    today = now.astimezone(ZONE).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((today - timedelta(days=days - 1)).timestamp())


async def client_event(user: User, platform: str, event: str) -> None:
    # Older clients may still send foreground events. Acknowledge them for compatibility.
    if _store is None or event == "active":
        return
    try:
        key = f"pp:telemetry:error:{_member(user.id)}:{platform}:{event}"
        if await _store.set(key, 1, nx=True, ex=10):
            record_error(platform, event)
    except RedisError:
        up.labels("redis").set(0)


async def record_activity(user_id: UUID) -> None:
    if _store is None:
        return
    try:
        async with _store.pipeline() as pipe:
            pipe.zadd(ACTIVE, {_member(user_id): time.time()}, gt=True)
            pipe.expire(ACTIVE, 31 * 86400)
            await pipe.execute()
    except RedisError:
        up.labels("redis").set(0)


async def forget_account(user_id: UUID) -> None:
    if _store is not None:
        with suppress(RedisError):
            await _store.zrem(ACTIVE, _member(user_id))


async def redis_snapshot(store: Redis, now: datetime) -> None:
    async with store.pipeline(transaction=False) as pipe:
        pipe.zremrangebyscore(ACTIVE, "-inf", f"({_start(now, 30)}")
        for period in (1, 7, 30):
            pipe.zcount(ACTIVE, _start(now, period), "+inf")
        pipe.info("memory")
        pipe.mget([PREFIX + name for name in (*HEARTBEATS, *EVENTS)])
        _, daily, weekly, monthly, memory, signals = await pipe.execute()
    for label, amount in zip(("dau", "wau", "mau"), (daily, weekly, monthly), strict=True):
        users.labels(label).set(amount)
    redis_memory.set(memory["used_memory"])
    for name, value in zip(HEARTBEATS, signals[: len(HEARTBEATS)], strict=True):
        if name != "nightly" or settings.nightly_recalc_enabled:
            worker_age.labels(name).set(max(0, now.timestamp() - float(value)) if value else 3 * 86400)
    for name, value in zip(EVENTS, signals[len(HEARTBEATS) :], strict=True):
        tasks.labels(name).set(int(value or 0))


async def database_snapshot(now: datetime) -> None:
    async with AsyncSessionLocal() as db:
        connections, blocked, slow = (
            await db.execute(
                text(
                    "SELECT count(*), count(*) FILTER (WHERE wait_event_type = 'Lock'), "
                    "count(*) FILTER (WHERE state='active' AND now()-query_start > interval '1 second') "
                    "FROM pg_stat_activity WHERE datname=current_database()"
                )
            )
        ).one()
        db_connections.set(connections)
        db_blocked.set(blocked)
        slow_queries.set(slow)
        overdue = await db.scalar(
            select(func.count())
            .select_from(WellnessEntry)
            .outerjoin(
                DailyMetric,
                and_(
                    DailyMetric.athlete_id == WellnessEntry.athlete_id, DailyMetric.date == WellnessEntry.date
                ),
            )
            .where(
                WellnessEntry.date >= now.date() - timedelta(days=2),
                WellnessEntry.created_at <= now - timedelta(minutes=5),
                DailyMetric.readiness.is_(None),
            )
        )
        missing.set(overdue or 0)


async def _probe(name: str, check: Awaitable[None]) -> None:
    try:
        async with asyncio.timeout(3):
            await check
        up.labels(name).set(1)
    except Exception as exc:
        # A failed dependency must not stop subsequent samples. Never export exception text.
        up.labels(name).set(0)
        record_error("api", "probe", f"{name} {type(exc).__name__}")


def read_containers(path: Path = Path("/run/playerpro-metrics/containers.json")) -> None:
    try:
        snapshot = json.loads(path.read_text())
        age = max(0, time.time() - float(snapshot["timestamp"]))
        container_age.set(age)
        if age > 180:
            containers.clear()
            return
        for service in ("api", "worker", "beat", "admin", "nginx", "postgres", "redis", "collector"):
            values = snapshot["services"].get(service, {})
            for stat in ("running", "restarts", "cpu", "memory"):
                containers.labels(service, stat).set(float(values.get(stat, 0)))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        container_age.set(-1)
        containers.clear()


async def _poll(store: Redis, broker: Redis) -> None:
    global _last_poll

    async def check_queue() -> None:
        queue.set(await broker.llen("playerpro"))

    last_failed = None
    while True:
        now = datetime.now(UTC)
        update_window(time.monotonic())
        with suppress(OSError):
            disk = shutil.disk_usage(Path(__file__).resolve().parents[2] / settings.media_dir / "avatars")
            disk_used.set(100 * disk.used / disk.total)
        await asyncio.gather(
            asyncio.to_thread(read_containers),
            _probe("postgres", database_snapshot(now)),
            _probe("redis", redis_snapshot(store, now)),
            _probe("broker", check_queue()),
        )
        _last_poll = time.monotonic()
        failed = registry.get_sample_value("pp_tasks", {"result": "failure"})
        if last_failed is not None and failed is not None and failed > last_failed:
            record_error("celery", "task_failure", f"count={int(failed - last_failed)}")
        last_failed = failed
        await asyncio.sleep(15)


async def _export_logs() -> None:
    async with httpx.AsyncClient(timeout=2, trust_env=False) as client:
        while True:
            await asyncio.sleep(3)
            await send_logs(client)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    global _store
    if not settings.metrics_port:
        yield
        return
    try:
        server, thread = start_http_server(
            settings.metrics_port, addr=settings.metrics_host, registry=registry
        )
    except OSError:
        logging.getLogger(__name__).error("Cannot bind internal metrics port")
        yield
        return
    _store = Redis.from_url(settings.redis_url, socket_timeout=0.3, socket_connect_timeout=0.3)
    broker = Redis.from_url(settings.celery_broker_url, socket_timeout=0.5, socket_connect_timeout=0.5)
    jobs = [asyncio.create_task(_poll(_store, broker))]
    if settings.otel_logs_endpoint:
        jobs.append(asyncio.create_task(_export_logs()))
    handler = SafeErrors(logging.WARNING)
    logging.getLogger("app").addHandler(handler)
    try:
        yield
    finally:
        logging.getLogger("app").removeHandler(handler)
        for job in jobs:
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
        await _store.aclose()
        _store = None
        await broker.aclose()
        await asyncio.to_thread(server.shutdown)
        server.server_close()
        thread.join(timeout=1)
