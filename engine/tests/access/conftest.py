"""People as devbrain describes them (brain-side/devbrain/seed.yaml), signed in with a Brain
person token, and the access module's hooks plugged in for every test here."""

from pathlib import Path

import pytest
import yaml

from tests.conftest import person_headers

DEVBRAIN_SEED = Path(__file__).parents[3] / "brain-side" / "devbrain" / "seed.yaml"


def devbrain() -> dict:
    return yaml.safe_load(DEVBRAIN_SEED.read_text(encoding="utf-8"))


def person(person_id: str) -> dict:
    return next(p for p in devbrain()["people"] if p["id"] == person_id)


def as_brain(person_id: str, method: str, path: str, **overrides) -> dict:
    """The Brain person token devbrain would sign for this person and call."""
    p = person(person_id)
    pos = [{"role": x["role"], "at": x["at"], "ref": x.get("ref")} for x in p.get("positions", [])]
    claims = {"pos": pos, "perms": sorted(p.get("perms", [])), "name": p["name"],
              "title": p.get("title", "")}
    claims.update(overrides)
    return person_headers(person_id, method, path, **claims)


@pytest.fixture(autouse=True)
def access_hooks():
    """Plug the access module's builders (a kernel test may have reset them) and forget who was
    recorded (the di tables are emptied between tests)."""
    from app.modules.access import service
    from app.platform import people

    people.set_actor_builder(service.build)
    people.set_preview_builder(service.actor_as_role)
    service.forget_seen()
    yield service
