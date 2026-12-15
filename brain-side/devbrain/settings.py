"""devbrain's settings, from the environment. Development and CI only: it refuses `APP_ENV=production`."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import httpx

LOCAL_DIR = Path(__file__).resolve().parent / ".local"
IMAGE_KEY_DIR = Path("/var/lib/devbrain")


def default_key_dir() -> Path:
    """`DEVBRAIN_KEY_DIR`; else /var/lib/devbrain when it exists and is writable (the image); else the git-ignored
    `devbrain/.local` beside this file (a checkout)."""
    if os.environ.get("DEVBRAIN_KEY_DIR"):
        return Path(os.environ["DEVBRAIN_KEY_DIR"])
    if IMAGE_KEY_DIR.is_dir() and os.access(IMAGE_KEY_DIR, os.W_OK):
        return IMAGE_KEY_DIR
    return LOCAL_DIR


def _flag(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    return default if value is None else value.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class DevBrainConfig:
    engine_url: str = "http://127.0.0.1:8020"
    key_dir: Path = field(default_factory=default_key_dir)
    db_path: str | None = None  # default: <key_dir>/devbrain.sqlite3; ":memory:" in tests
    service_token: str = ""
    seed_file: Path | None = None
    poll_outbox: bool = True
    poll_interval_seconds: float = 5.0
    secure_cookie: bool = False
    access_minutes: int = 15
    refresh_days: int = 7
    # Tests hand the engine in as a transport; a real run leaves it None.
    engine_transport: httpx.AsyncBaseTransport | None = None

    @classmethod
    def from_env(cls) -> DevBrainConfig:
        if os.environ.get("APP_ENV", "").strip().lower() == "production":
            raise RuntimeError("devbrain is for development and CI only; it refuses APP_ENV=production")
        return cls(
            engine_url=os.environ.get("DEVBRAIN_ENGINE_URL", "http://127.0.0.1:8020"),
            key_dir=default_key_dir(),
            db_path=os.environ.get("DEVBRAIN_DB") or None,
            service_token=os.environ.get("BRAIN_SERVICE_TOKEN", ""),
            seed_file=Path(os.environ["DEVBRAIN_SEED"]) if os.environ.get("DEVBRAIN_SEED") else None,
            poll_outbox=_flag("DEVBRAIN_POLL_OUTBOX", True),
            poll_interval_seconds=float(os.environ.get("DEVBRAIN_POLL_SECONDS", "5")),
            secure_cookie=_flag("DEVBRAIN_SECURE_COOKIE", False),
        )
