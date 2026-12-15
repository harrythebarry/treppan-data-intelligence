"""The route list: every route with what it needs. Read by the start-up check, the tests, and the
internal route Brain's forwarder reads (`GET /internal/v1/routes`), so the forwarded list
cannot drift from the engine.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from re import Pattern

from fastapi import APIRouter, Depends, FastAPI
from fastapi.routing import APIRoute, iter_route_contexts

from app.platform.access import Requirement, needs


def declare(router: APIRouter, table: Mapping[tuple[str, str], Requirement]) -> APIRouter:
    """Attach a declaration to every route of a router from a table keyed by (METHOD, path).
    Call it after the routes are defined and before the router is included. A route missing
    from the table, or a table entry with no route, is an error at import."""
    seen = set()
    for route in router.routes:
        if not isinstance(route, APIRoute):
            continue
        for method in sorted(route.methods):
            key = (method, route.path)
            if key not in table:
                raise LookupError(f"no access declared for {method} {route.path}")
            seen.add(key)
        requirements = {table[(m, route.path)] for m in route.methods}
        if len(requirements) != 1:
            raise LookupError(f"one declaration per route: {route.path}")
        route.dependencies.insert(0, Depends(needs(requirements.pop())))
    extra = set(table) - seen
    if extra:
        raise LookupError(f"declared routes that do not exist: {sorted(extra)}")
    return router


def _calls(dependant):
    if dependant is None:
        return
    yield dependant.call
    for sub in dependant.dependencies:
        yield from _calls(sub)


def access_of(route) -> Requirement | None:
    """The requirement an APIRoute declared (through `declare` or `Depends(needs(...))`)."""
    if not isinstance(route, APIRoute):
        return None
    for depends in route.dependencies:
        found = getattr(depends.dependency, "__access__", None)
        if found is not None:
            return found
    for call in _calls(route.dependant):
        found = getattr(call, "__access__", None)
        if found is not None:
            return found
    return None


# FastAPI's own documentation routes: served only outside production, no data.
DOC_PATHS = frozenset({"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"})


@dataclass(frozen=True)
class Entry:
    method: str
    path: str
    regex: Pattern
    requirement: Requirement | None


_cache: dict[int, tuple[int, list[Entry]]] = {}


def entries(app: FastAPI) -> list[Entry]:
    """Every API route as the app serves it (with its prefix), with its requirement. FastAPI
    nests included routers, so this reads its effective route contexts."""
    key, size = id(app), len(app.router.routes)
    cached = _cache.get(key)
    if cached and cached[0] == size:
        return cached[1]
    rows = []
    for context in iter_route_contexts(app.router.routes):
        original = context.original_route
        if not isinstance(original, APIRoute):
            continue
        requirement = access_of(original)
        for method in sorted(context.methods or ()):
            rows.append(Entry(method, context.path, context.path_regex, requirement))
    _cache[key] = (size, rows)
    return rows


def route_list(app: FastAPI) -> list[dict]:
    rows = [{"method": e.method, "path": e.path,
             "access": e.requirement.describe() if e.requirement else None}
            for e in entries(app)]
    return sorted(rows, key=lambda r: (r["path"], r["method"]))


def undeclared(app: FastAPI) -> list[str]:
    return [f"{r['method']} {r['path']}" for r in route_list(app) if r["access"] is None]


def match(app: FastAPI, method: str, path: str) -> Entry | None:
    """The route a request will reach, or None. HEAD is answered by the GET route."""
    method = "GET" if method == "HEAD" else method
    for entry in entries(app):
        if entry.method == method and entry.regex.match(path):
            return entry
    return None
