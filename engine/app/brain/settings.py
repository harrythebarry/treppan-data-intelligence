"""Settings of the engine's client for Brain's integration API (ARCHITECTURE section 7)."""

from __future__ import annotations

from urllib.parse import urlsplit

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class BrainSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BRAIN_", env_file=".env", extra="ignore")

    # The integration API's base, `/internal/data/v1` included:
    # http://devbrain:8021/internal/data/v1 locally, http://backend.apps.svc:8012/internal/data/v1 in the cluster.
    integration_url: str = ""
    # The engine's credential for the integration API, held by Brain too. Sent as a Bearer token.
    service_token: SecretStr = SecretStr("")
    connect_timeout_seconds: float = Field(2.0, gt=0)
    read_timeout_seconds: float = Field(10.0, gt=0)
    # Extra attempts after the first, only for calls that are safe to repeat (all of this client's are).
    retries: int = Field(2, ge=0, le=5)
    backoff_seconds: float = Field(0.2, ge=0)

    @property
    def configured(self) -> bool:
        return bool(self.integration_url and self.service_token.get_secret_value())


def is_devbrain(url: str) -> bool:
    """Whether a Brain URL points at devbrain (for the production start guard of section 10)."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return "devbrain" in host or parts.port == 8021
