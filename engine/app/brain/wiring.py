"""Joins the Brain client to the kernel at start-up.

Jobs that run later as a person (a scheduled send, a lens check, a verification) re-derive that person's access from
who they are now. In `brain` mode that answer comes from Brain's integration API. Called once by the API and once by
the worker; does nothing when Brain is not configured, so dev mode and the tests keep the seeded personas.
"""

from __future__ import annotations

from app.platform.people import set_people_source

from .client import brain
from .settings import BrainSettings


def register_people_source() -> bool:
    """Register Brain as the people source when it is configured. Returns whether it did."""
    if not BrainSettings().configured:
        return False
    set_people_source(lambda person_id: brain().positions(person_id))
    return True
