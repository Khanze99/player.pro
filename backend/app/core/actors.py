"""Internal actor context; never parsed from a product API request or JWT."""

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class SystemAdminActor:
    id: uuid.UUID
    org_id: uuid.UUID
