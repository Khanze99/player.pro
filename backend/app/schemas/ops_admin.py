"""Validated input to the isolated system console."""

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from app.schemas.organization import InvitationCreateIn


class SystemPasswordIn(BaseModel):
    password: SecretStr = Field(min_length=16, max_length=128)

    @field_validator("password")
    @classmethod
    def nonblank(cls, password: SecretStr) -> SecretStr:
        if not password.get_secret_value().strip():
            raise ValueError("Пароль не может состоять только из пробелов")
        return password


class OpsLoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1, max_length=32)
    password: SecretStr = Field(min_length=1, max_length=128)


class OpsInvitationIn(InvitationCreateIn):
    org_id: uuid.UUID
    confirm: Literal["yes"]


class OpsRecalcIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    org_id: uuid.UUID
    scope: Literal["athlete", "team"]
    resource_id: uuid.UUID
    end_date: date
    confirm: Literal["yes"]


class OpsAvatarIn(BaseModel):
    org_id: uuid.UUID
    athlete_id: uuid.UUID
    confirm: Literal["yes"]
