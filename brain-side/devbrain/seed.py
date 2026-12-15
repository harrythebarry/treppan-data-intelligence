"""devbrain's seed: people, roles and the organisation, read from `seed.yaml`. Development only."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from data_proxy.token import PersonClaims, Position, positions_from

SEED_FILE = Path(__file__).with_name("seed.yaml")


@dataclass(frozen=True)
class SeedPerson:
    id: str
    name: str
    title: str
    positions: tuple[Position, ...]
    perms: frozenset[str]
    active: bool = True

    @property
    def initials(self) -> str:
        return "".join(part[0] for part in self.name.split()[:2]).upper()

    def claims(self) -> PersonClaims:
        return PersonClaims(id=self.id, name=self.name, title=self.title, positions=self.positions, perms=self.perms)


@dataclass(frozen=True)
class SeedProject:
    id: str
    name: str
    company_id: str | None
    department_id: str | None
    lead_id: str | None
    data_projects: tuple[str, ...]
    members: tuple[str, ...]
    work_areas: tuple[tuple[str, str], ...] = ()


@dataclass
class Seed:
    companies: list[dict[str, Any]]
    departments: list[dict[str, Any]]
    projects: dict[str, SeedProject]
    people: dict[str, SeedPerson]
    series: list[dict[str, Any]]
    meetings: dict[str, dict[str, Any]]
    records: list[dict[str, Any]]
    extra_members: dict[str, set[str]] = field(default_factory=dict)

    # -- the visibility rule devbrain uses where Brain would use its own -------------------------------------
    def members_of(self, project_id: str) -> set[str]:
        project = self.projects.get(project_id)
        if project is None:
            return set()
        base = set(project.members)
        if project.lead_id:
            base.add(project.lead_id)
        return base | self.extra_members.get(project_id, set())

    def can_open(self, person_id: str, project_id: str | None) -> bool:
        """Group roles open everything; a company or department role opens its projects; members open theirs.
        A record with no project is opened only at the group."""
        person = self.people.get(person_id)
        if person is None or not person.active:
            return False
        if any(p.at == "group" for p in person.positions):
            return True
        if project_id is None:
            return False
        project = self.projects.get(project_id)
        if project is None:
            return False
        for p in person.positions:
            if p.at == "company" and p.ref == project.company_id:
                return True
            if p.at == "department" and p.ref == project.department_id:
                return True
            if p.at == "project" and p.ref == project.id:
                return True
        return person_id in self.members_of(project_id)

    def mappings(self) -> dict[str, Any]:
        """Brain ids to data names: what the engine's di.mappings would hold for this seed."""
        return {
            "companies": {c["id"]: c["data_business"] for c in self.companies if c.get("data_business")},
            "projects": {p.id: list(p.data_projects) for p in self.projects.values() if p.data_projects},
        }


def load_seed(path: str | Path = SEED_FILE) -> Seed:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    people = {
        p["id"]: SeedPerson(
            id=p["id"], name=p["name"], title=p.get("title", ""), positions=positions_from(p.get("positions") or []),
            perms=frozenset(p.get("perms") or []), active=bool(p.get("active", True)),
        )
        for p in raw["people"]
    }
    projects = {
        p["id"]: SeedProject(
            id=p["id"], name=p["name"], company_id=p.get("company_id"), department_id=p.get("department_id"),
            lead_id=p.get("lead_id"), data_projects=tuple(p.get("data_projects") or []),
            members=tuple(p.get("members") or []),
        )
        for p in raw["projects"]
    }
    areas = raw.get("finance_operations_areas") or []
    for company in raw["companies"]:
        slug = company["id"].removeprefix("co-")
        pid = f"prj-finops-{slug}"
        projects[pid] = SeedProject(
            id=pid, name=f"Finance operations - {company['name']}", company_id=company["id"], department_id=None,
            lead_id="omar", data_projects=(), members=("omar",),
            work_areas=tuple((f"{pid}-{a.lower()}", a) for a in areas),
        )
    for project in projects.values():
        for member in (*project.members, project.lead_id):
            if member and member not in people:
                raise ValueError(f"seed: project {project.id} names unknown person {member}")
    meetings = raw.get("meetings") or {}
    return Seed(
        companies=raw["companies"], departments=raw["departments"], projects=projects, people=people,
        series=meetings.get("series") or [], meetings={m["id"]: m for m in meetings.get("meetings") or []},
        records=raw.get("records") or [],
    )
