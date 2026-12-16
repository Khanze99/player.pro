"""Лимиты публичных форм; proxy-заголовки — только от настроенного ingress."""

import time
from ipaddress import ip_address, ip_network

import redis.asyncio as redis
from fastapi import HTTPException, Request

from app.config import settings
from app.core.security import hash_token

_memory_limits: dict[str, tuple[int, float]] = {}


def reset_public_limits() -> None:
    _memory_limits.clear()


async def limit_public_request(request: Request, namespace: str) -> None:
    peer = request.client.host if request.client else "unknown"
    try:
        trusted = any(
            ip_address(peer) in ip_network(cidr.strip())
            for cidr in settings.public_trusted_proxy_cidrs.split(",")
            if cidr.strip()
        )
        if trusted:
            peer = str(ip_address(request.headers.get("x-real-ip", peer)))
    except ValueError:
        pass
    await limit_hourly(f"public:{namespace}:{hash_token(peer)}", settings.public_requests_per_hour)


async def limit_hourly(key: str, maximum: int) -> None:
    if settings.otp_store == "memory":
        count, expiry = _memory_limits.get(key, (0, 0.0))
        if expiry <= time.monotonic():
            count, expiry = 0, time.monotonic() + 3600
        count += 1
        _memory_limits[key] = count, expiry
    else:
        async with redis.from_url(settings.redis_url, decode_responses=True) as store:
            # INCR+EXPIRE в одной операции: не оставляем бессрочный ключ при сбое.
            count = await store.eval(
                "local n=redis.call('INCR',KEYS[1]); "
                "if n==1 then redis.call('EXPIRE',KEYS[1],3600) end; return n",
                1,
                key,
            )
    if count > maximum:
        raise HTTPException(status_code=429, detail="Слишком много запросов. Попробуйте позже.")
