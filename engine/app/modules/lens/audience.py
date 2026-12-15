"""Who hears of a signal: a lens's audience groups and named people, its subscribers and the signal's owner. Nobody is
named who may not read it: every person is asked for with their own access, as it is now."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping

from app.brain import BrainError, BrainUnavailable, brain
from app.modules.access import service as access
from app.modules.figures import service as figures
from app.platform.actor import Actor, no_access
from app.platform.people import actor_for_person

from .catalogue import CFO, FOLLOWERS, LEADS, OWNER

logger = logging.getLogger(__name__)


class Directory:
    """People for one run: who holds a team or a role, and each one's access. Every answer is asked for once. When
    Brain is away, only the people this app has already met are found."""

    def __init__(self) -> None:
        self.known = {r["id"]: r for r in access.known_people()}
        self.actors: dict[str, Actor] = {}
        self.teams: dict[str, list[str]] = {}
        self._org = None

    def actor(self, person: str) -> Actor:
        if person not in self.actors:
            try:
                self.actors[person] = actor_for_person(person)
            except (BrainError, BrainUnavailable):
                self.actors[person] = no_access(person)
        return self.actors[person]

    def search(self, words: str) -> list[str]:
        if words not in self.teams:
            wanted = figures.fold(words)
            roles, _ = access.read_state()
            met = [p for p, row in self.known.items()
                   if wanted in figures.fold(row.get("title") or "") or any(
                       wanted in figures.fold(roles[x.role].name if x.role in roles else x.role)
                       for x in access.positions_of(row))]
            try:
                met += [p.id for p in brain().search_people(words, 20) if p.active]
            except (BrainError, BrainUnavailable):
                logger.info("audience_without_brain")
            self.teams[words] = list(dict.fromkeys(met))
        return self.teams[words]

    def lead_of(self, project: str | None) -> list[str]:
        if not project:
            return []
        if self._org is None:
            try:
                self._org = brain().org()
            except (BrainError, BrainUnavailable):
                return []
        return [p.lead_id for p in self._org.projects
                if p.lead_id and not p.archived and figures.fold(p.name) == figures.fold(project)]


def followers(kpis: Iterable[str]) -> list[str]:
    """People who follow a board that draws this KPI, once the boards module says who they are."""
    try:
        from app.modules.boards.service import followers_of_kpis
    except ImportError:
        return []
    return list(followers_of_kpis(list(kpis)))


def owners_of(people: Directory, team: str, may_read: Callable[[Actor], bool]) -> list[str]:
    return [p for p in people.search(team) if may_read(people.actor(p))]


def resolve(people: Directory, lens: Mapping, kpi: str, team: str, place: Mapping | None,
            may_read: Callable[[Actor], bool], subscribers: Iterable[str] = (), owner: str | None = None) -> list[str]:
    """The people told, each of whom may read it; the CFO only when the KPI's owner cannot be found."""
    audience = lens["audience"]
    groups = audience.get("groups") or []
    team_people = owners_of(people, team, may_read)
    found: list[str] = [*([owner] if owner else [])]
    if OWNER in groups:
        found += team_people
    if CFO in groups and not team_people:
        found += people.search("CFO")
    if LEADS in groups:
        found += people.lead_of((place or {}).get("project"))
    if FOLLOWERS in groups:
        found += followers([kpi])
    found += [*(audience.get("people") or []), *subscribers]
    return [p for p in dict.fromkeys(found) if may_read(people.actor(p))]
