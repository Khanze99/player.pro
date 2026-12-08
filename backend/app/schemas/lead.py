import uuid
from typing import Literal

from pydantic import BaseModel, Field, field_validator

LEAD_CONSENT_VERSION = "lead-2026-12-08"


class LeadCreateIn(BaseModel):
    model_config = {"extra": "forbid", "str_strip_whitespace": True}

    submission_id: uuid.UUID = Field(default_factory=uuid.uuid4)
    name: str = Field(min_length=1, max_length=128)
    organization: str = Field(default="", max_length=255)
    contact: str = Field(min_length=3, max_length=255)
    role: Literal["coach", "medic", "admin", "personal", "investor"]
    message: str = Field(default="", max_length=1000)
    consent: Literal[True]
    consent_version: Literal["lead-2026-12-08"]
    website: str = Field(default="", max_length=0)

    @field_validator("name", "organization", "contact", "message")
    @classmethod
    def no_control_characters(cls, value: str) -> str:
        if any(ord(char) < 32 and char not in "\n\t" for char in value):
            raise ValueError("Недопустимые символы")
        return value


class LeadAcceptedOut(BaseModel):
    id: uuid.UUID
    accepted: bool = True
