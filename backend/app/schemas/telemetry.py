from typing import Literal

from pydantic import BaseModel, ConfigDict


class ClientEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    platform: Literal["android", "ios", "pwa", "web"]
    event: Literal["active", "js_error", "unhandled_rejection", "render_error"]
