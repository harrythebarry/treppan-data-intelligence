"""Settings of the access module (env prefix ACCESS_)."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class AccessSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ACCESS_", env_file=".env", extra="ignore")

    # Seed di.mappings from seed.yaml (devbrain's organisation) when the table is empty. Left unset it is on for
    # APP_ENV local and test and off in production, where a real Brain's ids are mapped in Admin.
    seed_mappings: bool | None = None

    def seeds_mappings(self) -> bool:
        if self.seed_mappings is not None:
            return self.seed_mappings
        from app.config import settings

        return settings().app_env in ("local", "test")


@lru_cache
def access_settings() -> AccessSettings:
    return AccessSettings()
