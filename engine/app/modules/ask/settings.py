"""Settings of Ask, its model rule and the assistants' door (MCP). Every default is the closed one."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class AskSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_prefix="ASK_")

    # No model anywhere in the product, even when one is set up: Ask and the boards designer match words to KPIs by code,
    # and what needs a model says so.
    certified_only: bool = False
    # The models on the gateway that run on our own machines, by the name the gateway knows them by (JSON list). A
    # gateway can also serve hosted models, so being on it is not enough. Nothing is approved until it is named here.
    approved_local_models: list[str] = []
    # An assistant that reads through the MCP hands what it reads to a model of its own. On real data that is allowed
    # only when the operator states that the assistant runs on an approved local model.
    assistant_is_local: bool = False
    # How long an answer that needs the model may keep a caller waiting.
    wait_seconds: int = Field(100, ge=1, le=110)


@lru_cache
def ask_settings() -> AskSettings:
    return AskSettings()
