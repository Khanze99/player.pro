"""Password hashing for the isolated system root, never for product OTP users."""

import asyncio
from threading import BoundedSemaphore

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError
from pydantic import SecretStr

_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1, type=Type.ID)
# Keep the cap inside the thread: cancellation must not free a slot while Argon2 still runs.
_slots = BoundedSemaphore(2)


def _hash(password: str) -> str:
    with _slots:
        return _hasher.hash(password)


async def hash_password(password: SecretStr) -> str:
    return await asyncio.to_thread(_hash, password.get_secret_value())


def _verify(encoded: str, password: str) -> bool:
    with _slots:
        try:
            return _hasher.verify(encoded, password)
        except (VerificationError, InvalidHashError):
            return False


async def verify_password(encoded: str, password: SecretStr) -> bool:
    return await asyncio.to_thread(_verify, encoded, password.get_secret_value())
