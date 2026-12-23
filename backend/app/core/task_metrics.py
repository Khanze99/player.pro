"""Small bounded Redis signals shared by beat, prefork workers and the metrics reader."""

import time
from functools import lru_cache

from celery import signals
from redis import Redis
from redis.exceptions import RedisError

from app.config import settings

PREFIX = "pp:telemetry:celery:"
EVENTS = ("success", "failure", "retry")
HEARTBEATS = ("worker", "beat", "processed", "nightly")
last_pulse = 0.0


@lru_cache(maxsize=1)
def _client() -> Redis:
    return Redis.from_url(settings.redis_url, socket_timeout=0.15, socket_connect_timeout=0.15)


def pulse(name: str) -> None:
    try:
        _client().set(PREFIX + name, time.time(), ex=3 * 86400)
    except RedisError:
        pass


def heartbeat(**kwargs) -> None:
    global last_pulse
    now = time.monotonic()
    if now - last_pulse >= 15:
        last_pulse = now
        pulse("worker")


def published(sender=None, **kwargs) -> None:
    # The outbox job is scheduled once per minute even if no leads are pending.
    if sender == "app.tasks.lead_tasks.deliver":
        pulse("beat")


def completed(sender=None, state=None, retval=None, **kwargs) -> None:
    result = (state or "").lower()
    if result not in EVENTS:
        return
    try:
        with _client().pipeline(transaction=False) as pipe:
            pipe.incr(PREFIX + result)
            if result == "success" and not (isinstance(retval, dict) and retval.get("skipped")):
                if sender.name == "app.tasks.lead_tasks.deliver":
                    pipe.set(PREFIX + "processed", time.time(), ex=3 * 86400)
                elif sender.name == "app.tasks.analytics_tasks.recalc_all":
                    pipe.set(PREFIX + "nightly", time.time(), ex=3 * 86400)
            pipe.execute()
    except RedisError:
        pass


def connect() -> None:
    signals.heartbeat_sent.connect(heartbeat, weak=False)
    signals.after_task_publish.connect(published, weak=False)
    signals.task_postrun.connect(completed, weak=False)
