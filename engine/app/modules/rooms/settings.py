"""Settings of the rooms module (env prefix ROOMS_)."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

REOPEN_DAYS = 30
PREREAD_HOURS = 2
LIVE_DAYS = (1, 7, 14, 30)


class RoomsSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ROOMS_", env_file=".env", extra="ignore")

    # The live feed. Every open room looks at the database together, once in `feed_look_seconds` a process.
    feed_look_seconds: float = 1.0
    # A quiet feed still says it is there, and checks the person's access, this often. Brain's forwarder drops a
    # stream that is silent for two minutes.
    feed_beat_seconds: float = 20.0
    # A feed ends after this and the app opens it again, so no stream outlives a deploy or a lost connection for long.
    feed_life_seconds: float = 600.0
    # New messages are told once the thread has been quiet to this person for this long, and once a day a room.
    digest_after_minutes: int = 15


@lru_cache
def rooms_settings() -> RoomsSettings:
    return RoomsSettings()
