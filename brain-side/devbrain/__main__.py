"""`python -m devbrain`: devbrain on 127.0.0.1:8021 (DEVBRAIN_HOST / DEVBRAIN_PORT to change)."""

from __future__ import annotations

import os

import uvicorn

if __name__ == "__main__":
    uvicorn.run("devbrain.main:app", host=os.environ.get("DEVBRAIN_HOST", "127.0.0.1"),
                port=int(os.environ.get("DEVBRAIN_PORT", "8021")))
