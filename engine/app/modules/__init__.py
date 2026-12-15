"""The module loader: every `app/modules/<name>/router.py` that defines `router` is mounted under
`/api/data/v1`. A module never edits app/main.py or app/config.py to be added.

A module folder holds router.py (HTTP only), service.py (logic), schemas.py (Pydantic) and
settings.py (its own settings class). Modules are mounted in name order; a module whose import
fails stops the engine from starting, so a broken module is seen at once.
"""

from __future__ import annotations

import importlib
import pkgutil
from pathlib import Path

from fastapi import APIRouter, FastAPI

PREFIX = "/api/data/v1"


def module_names() -> list[str]:
    here = Path(__file__).parent
    return sorted(info.name for info in pkgutil.iter_modules([str(here)])
                  if info.ispkg and not info.name.startswith("_")
                  and (here / info.name / "router.py").is_file())


def load_modules(package: str = "app.modules") -> list[str]:
    """Import every module without mounting it, for processes that serve no HTTP (the worker, the command line).
    Importing is what plugs a module's hooks into the kernel: who may see what, tracked figures, job handlers.
    A process that skips this treats every person as having no access."""
    names = module_names()
    for name in names:
        importlib.import_module(f"{package}.{name}.router")
    return names


def mount_modules(app: FastAPI, package: str = "app.modules") -> list[str]:
    mounted = []
    for name in module_names():
        module = importlib.import_module(f"{package}.{name}.router")
        router = getattr(module, "router", None)
        if not isinstance(router, APIRouter):
            raise TypeError(f"app/modules/{name}/router.py must define `router` (an APIRouter)")
        app.include_router(router, prefix=PREFIX)
        mounted.append(name)
    return mounted
