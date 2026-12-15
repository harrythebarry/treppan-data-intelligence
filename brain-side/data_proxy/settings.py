"""Settings the forwarder reads. Brain builds one from its `IngestionSettings` (see WIRING.md); devbrain from env."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class DataProxySettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    engine_url: str = Field(description="The data engine's base URL inside the cluster, e.g. http://data-engine:8020")
    connect_timeout_seconds: float = Field(2.0, gt=0, description="A dead engine is noticed this fast")
    read_timeout_seconds: float = Field(15.0, gt=0, description="An ordinary call's answer")
    stream_read_timeout_seconds: float = Field(120.0, gt=0, description="Silence allowed between chunks of a stream")
    token_ttl_seconds: int = Field(60, gt=0, le=60, description="Life of a person token (at most 60 s)")
    route_list_ttl_seconds: float = Field(60.0, gt=0, description="How long the engine's route list is trusted")
    route_list_max_stale_seconds: float = Field(
        600.0, ge=0, description="How long a list may be used past its TTL while the engine cannot be asked"
    )
    requests_per_minute: int = Field(600, gt=0, description="Forwarded calls per person per minute, per Brain pod")
    max_in_flight: int = Field(24, gt=0, description="Calls one person may have running at once, streams included")
    max_jobs: int = Field(2, gt=0, description="Calls on routes the engine marks as jobs, per person at once")
    max_body_bytes: int = Field(10 * 1024 * 1024, gt=0, description="Largest request body forwarded")
