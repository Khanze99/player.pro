"""Privacy-safe auth diagnostics. No contact values, codes, hashes of codes or tokens."""

import hashlib
import hmac
import logging
import uuid
from dataclasses import dataclass, field
from typing import Literal

from app.config import settings

logger = logging.getLogger("app.auth")
OtpOperation = Literal["request", "verify"]


def identifier_log_key(normalized_identifier: str) -> str:
    # A keyed, domain-separated digest prevents dictionary lookup from the logs alone.
    return hmac.new(
        settings.secret_key.encode(),
        b"playerpro:auth-log:v1:" + normalized_identifier.encode(),
        hashlib.sha256,
    ).hexdigest()[:32]


@dataclass
class AuthAttempt:
    operation: OtpOperation
    identifier_key: str = "-"
    kind: str = "unknown"
    channel: str = "unknown"
    user_id: uuid.UUID | None = None
    id: uuid.UUID = field(default_factory=uuid.uuid4)
    failure_reason: str | None = None

    def emit(self, event: str, reason: str = "-") -> None:
        logger.info(
            "auth_event=%s attempt_id=%s user_id=%s identifier_key=%s kind=%s channel=%s reason=%s",
            event,
            self.id,
            self.user_id or "-",
            self.identifier_key,
            self.kind,
            self.channel,
            reason,
        )
