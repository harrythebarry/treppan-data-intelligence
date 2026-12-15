"""Write docs/API.md from the engine's own route list.

Run from engine/ with the engine's environment:

    uv run python -m scripts.write_api_doc            # writes ../docs/API.md
    uv run python -m scripts.write_api_doc --check    # exit 1 if the file is out of date (for CI)
    uv run python -m scripts.write_api_doc --stdout   # print instead of writing

What it reads: the route list (`app.platform.routes.entries`, the same list Brain's forwarder uses), each route's
declared access, the request and response shapes FastAPI derives (`app.openapi()`), the handler's docstring, and the
error codes the handler names in its own source. It makes no database call and no model call.

What it cannot know: a route that returns a plain dict has no declared response shape, and an error raised deep in a
service is not traced. Both are said in the file. The contract for the shapes is the web app's TypeScript
(`web/src/features/data/types.ts`).
"""

from __future__ import annotations

import ast
import inspect
import re
import sys
import textwrap
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / "docs" / "API.md"

PRODUCT = "/api/data/v1"
ENGINE = "/api/v1"
INTERNAL = "/internal/v1"

PARTS_WORDS = {
    "boards": "Boards", "publish": "Publish", "lens": "Lens", "lensManage": "Manage lenses", "rooms": "Rooms",
    "evidence": "Evidence", "playbooks": "Playbooks", "admin": "Admin", "certify": "Certify KPIs",
    "sources": "Sources",
}
LEVEL_WORDS = {"tracked": "tracked", "view": "view", "export": "export"}

PRODUCT_GROUPS = OrderedDict([
    ("me", "The signed-in person"), ("home", "Home"), ("kpis", "KPIs, figures and widgets"),
    ("figures", "KPIs, figures and widgets"), ("widgets", "KPIs, figures and widgets"),
    ("boards", "Databoards"), ("board-subscriptions", "Databoards"), ("weekly-brief", "Databoards"),
    ("templates", "Databoards"), ("work-tiles", "Databoards"),
    ("lenses", "Data Lens"), ("signals", "Data Lens"), ("alerts", "Data Lens"), ("watches", "Data Lens"),
    ("tracked-tasks", "Data Lens"), ("attention", "Data Lens"), ("monday", "Data Lens"), ("tasks", "Data Lens"),
    ("rooms", "Datarooms"), ("evidence", "Evidence Intelligence"), ("cases", "Evidence Intelligence"),
    ("playbooks", "Evidence Intelligence"), ("claims", "Evidence Intelligence"), ("meetings", "Evidence Intelligence"),
    ("ask", "Ask, search and MCP"), ("search", "Ask, search and MCP"), ("mcp", "Ask, search and MCP"),
    ("admin", "Admin and sources"), ("audit", "Admin and sources"), ("deleted", "Admin and sources"),
    ("dimensions", "KPIs, figures and widgets"), ("evidence-packs", "Evidence Intelligence"), ("access", "Access"), ("roles", "Access"), ("people", "Access"),
])


# ---- reading the app ------------------------------------------------------------------------------------------
def load_app():
    sys.path.insert(0, str(ROOT / "engine"))
    from app.main import app

    return app


def contexts(app):
    from fastapi.routing import APIRoute, iter_route_contexts

    for context in iter_route_contexts(app.router.routes):
        original = context.original_route
        if isinstance(original, APIRoute):
            yield context, original


def words_for_access(access: str | None) -> str:
    if access is None:
        return "NOT DECLARED (a defect)"
    kind, _, rest = access.partition(":")
    if kind == "signed_in":
        return "any signed-in person"
    if kind == "public":
        return "no sign-in"
    if kind == "internal":
        return "Brain's service token"
    if kind == "part":
        names = [PARTS_WORDS.get(p, p) for p in rest.split("|")]
        return "the " + " or ".join(names) + " part"
    if kind == "level":
        domain, _, minimum = rest.partition(">=")
        return f"{LEVEL_WORDS.get(minimum, minimum)} level on {domain}"
    if kind == "owner":
        return f"the owner of the {rest}"
    return access


def group_of(path: str) -> tuple[str, str]:
    """(API, group title) for a path."""
    if path.startswith(PRODUCT + "/"):
        first = path[len(PRODUCT) + 1:].split("/")[0].split(":")[0]
        return "Product API", PRODUCT_GROUPS.get(first, "Other product routes (" + first + ")")
    if path.startswith(ENGINE + "/"):
        first = path[len(ENGINE) + 1:].split("/")[0].split(":")[0]
        return "Engine API", first
    if path.startswith(INTERNAL):
        return "Internal routes (Brain's service)", "Brain's service"
    if path == "/metrics":
        return "Engine API", "metrics (no sign-in; Prometheus only)"
    return "Other", "Other"


def resolve(schema: dict, components: dict, depth: int = 0) -> str:
    """A short text for a JSON schema: a type name, or `{field, field?}` for an object."""
    if not schema:
        return "not declared"
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        target = components.get(name, {})
        if depth == 0 and target.get("properties"):
            return f"{name} {describe_object(target, components)}"
        return name
    if "anyOf" in schema:
        parts = [resolve(s, components, depth + 1) for s in schema["anyOf"]]
        return " or ".join(p for p in parts if p != "null") + (" or null" if "null" in parts else "")
    kind = schema.get("type")
    if kind == "array":
        return "list of " + resolve(schema.get("items", {}), components, depth + 1)
    if "enum" in schema:
        return "one of " + ", ".join(str(v) for v in schema["enum"])
    if kind == "object" and schema.get("properties"):
        return describe_object(schema, components)
    return kind or "any"


def describe_object(schema: dict, components: dict) -> str:
    required = set(schema.get("required", []))
    fields = []
    for name, sub in schema.get("properties", {}).items():
        mark = "" if name in required else "?"
        fields.append(f"{name}{mark}: {resolve(sub, components, 1)}")
    return "{" + "; ".join(fields) + "}"


CODE = re.compile(r"""\b(?:DataError|ServiceError|NotFound|Forbidden)\(\s*["']([a-z_]+)["']""")


def codes_named(endpoint) -> list[str]:
    try:
        source = textwrap.dedent(inspect.getsource(endpoint))
        ast.parse(source)
    except (OSError, TypeError, SyntaxError):
        return []
    return sorted(set(CODE.findall(source)))


def source_flags(endpoint) -> dict[str, bool]:
    try:
        source = inspect.getsource(endpoint)
    except (OSError, TypeError):
        source = ""
    return {"idempotent": "write(" in source or "idempotency_key" in source,
            "if_match": "if_match(" in source}


def errors_for(method: str, access: str | None, has_path_param: bool, has_body: bool, flags: dict, named: list[str]):
    out = []
    kind = (access or "").partition(":")[0]
    if kind not in ("public",):
        out.append("401 unauthenticated (no valid sign-in)")
    if kind in ("part", "level", "owner"):
        out.append("403 forbidden or out_of_scope (the role or the rows do not cover it)")
    if kind == "owner":
        out.append("403 not_owner")
    if has_path_param:
        out.append("404 not_found (also for an object the person may not open)")
    if flags["idempotent"]:
        out.append("422 invalid (no Idempotency-Key, or one reused for a different change)")
    if flags["if_match"]:
        out.append("409 version_conflict (stale If-Match; `current` holds the present object)")
    if has_body:
        out.append("422 invalid (the body does not fit the shape)")
    extra = [c for c in named if c not in ("unauthenticated", "forbidden", "not_found", "not_owner", "out_of_scope",
                                           "version_conflict", "invalid")]
    if extra:
        out.append("named in the handler: " + ", ".join(extra))
    return out


# ---- writing -------------------------------------------------------------------------------------------------
def block(context, route, access: str | None, components: dict, operation: dict) -> list[str]:
    method = sorted(context.methods - {"HEAD", "OPTIONS"})[0] if context.methods else "GET"
    path = context.path
    doc = inspect.getdoc(route.endpoint) or ""
    first = doc.split("\n\n")[0].replace("\n", " ").strip() if doc else ""
    lines = [f"#### `{method} {path}`", ""]
    if first:
        lines.append(first)
        lines.append("")
    lines.append(f"- Needs: {words_for_access(access)} (`{access}`)")
    params = operation.get("parameters", [])
    path_params = [p["name"] for p in params if p["in"] == "path"]
    query = [p for p in params if p["in"] == "query"]
    if path_params:
        lines.append("- Path: " + ", ".join(f"`{n}`" for n in path_params))
    if query:
        lines.append("- Query: " + ", ".join(
            f"`{p['name']}`{'' if p.get('required') else '?'}: {resolve(p.get('schema', {}), components, 1)}"
            for p in query))
    body = operation.get("requestBody", {}).get("content", {})
    schema = next(iter(body.values()), {}).get("schema") if body else None
    if schema is not None:
        lines.append("- Request body: " + resolve(schema, components))
    flags = source_flags(route.endpoint)
    headers = []
    if flags["idempotent"] and method != "GET":
        headers.append("`Idempotency-Key`")
    if flags["if_match"]:
        headers.append("`If-Match`")
    if headers:
        lines.append("- Headers required: " + ", ".join(headers))
    ok = [(code, spec) for code, spec in operation.get("responses", {}).items() if code.startswith("2")]
    for code, spec in ok[:1]:
        content = spec.get("content", {})
        shape = next(iter(content.values()), {}).get("schema") if content else None
        if shape:
            lines.append(f"- Response {code}: " + resolve(shape, components))
        else:
            declared = "no body" if code == "204" else "a JSON body whose shape the handler does not declare"
            lines.append(f"- Response {code}: {declared}")
    named = codes_named(route.endpoint)
    errors = errors_for(method, access, bool(path_params), schema is not None, flags, named)
    if errors:
        lines.append("- Errors: " + "; ".join(errors))
    lines.append(f"- Code: `{route.endpoint.__module__}.{route.endpoint.__name__}`")
    lines.append("")
    return lines


HEAD = """# API reference

This file is generated. Do not edit it by hand. To refresh it, run this from `engine/`:

```bash
uv run python -m scripts.write_api_doc
```

It reads the engine's own route list, so a route that exists is listed and a route that is gone is not. Check it is
current with `uv run python -m scripts.write_api_doc --check`.

**{total} routes**: {product} in the product API, {engine} in the engine API, {internal} internal.

## How to read this file

There are three sets of routes.

| Set | Base path | Who calls it | Sign-in |
|---|---|---|---|
| Product API | `/api/data/v1` | The web app, through Brain's forwarder (`/brain/data/v1/...`) | A 60-second person token from Brain |
| Engine API | `/api/v1` | The finance screens, through the forwarder (`/brain/data/engine/v1/...`) | The same person token |
| Internal | `/internal/v1` | Brain's backend only | A service token (`aud: data-engine-internal`) |

The engine has no public route. Two health routes and one `/metrics` route answer with no sign-in and carry no data.

### What every product route does the same way

- **Sign-in.** A missing, expired, replayed or wrongly addressed token is 401 before the route runs. Every route
  declares what it needs; the "Needs" line says which. A route with no declaration is a defect, and a test fails on it.
- **Needs.** "A part" is a right of the person's role or a Brain permission (boards, publish, lens, lensManage, rooms,
  evidence, playbooks, admin, certify, sources). "A level on a domain" is `tracked`, `view` or `export` on one of
  cash, receivables, payables, vat, close, projects, sales, profit, work. "Owner" means the person made the object.
  Figures are always cut to the rows the person's scope covers, even when the route itself is open.
- **Reads.** Lists answer `{{"items": [...], "next": "<cursor>" or null}}`; pass `?cursor=&limit=`. A field outside the
  person's access is left out and `hiddenCount` says how many.
- **Writes.** Send `Idempotency-Key`. A repeat with the same key and body returns the first answer. Updates and
  deletes send `If-Match: <version>`; a stale version answers 409 with the present object in `current`.
- **Deletes** are soft. `DELETE` answers the `SoftDeleted` shape with `restoreUntil` (30 days); `POST .../{{id}}:restore`
  brings it back. Records (a closed room, a recorded decision, a decided case, an audit entry) answer 409 `is_record`.
- **Previewing.** `X-Data-Preview-As: <role id>` is honoured only for a data administrator, and writes are refused
  while previewing.
- **Errors** on the product and internal routes are `application/problem+json`:
  `{{"type", "code", "title", "status", "detail", "current"?, "requestId"?}}`. Codes: `out_of_scope` 403, `forbidden`
  403, `not_owner` 403, `unauthenticated` 401, `not_found` 404, `version_conflict` 409, `has_decision` 409,
  `last_page` 409, `is_record` 409, `needs_reason` 422, `figure_in_title` 422, `needs_target` 422,
  `needs_evidence` 422, `invalid` 422, `data_unavailable` 503. The engine API keeps its own shape,
  `{{"error": {{"code", "message"}}, "request_id"}}`.
- **No figure in words that leave the engine.** A title, task text, notification or link holding a digit that is a
  figure is refused with `figure_in_title`.
- **Forwarding.** Brain forwards only the routes in this file that need a signed-in person (not internal, not public).
  Anything else answers 404 through Brain. See `docs/contracts/forwarded-routes.md`.

### What this file does not say

- The **Response** line shows a shape only where the handler declares one. Many handlers return a plain object and the
  line says so. The contract for those shapes is the web app's TypeScript: `web/src/features/data/types.ts` and the
  `*.repository.ts` files beside it.
- The **Errors** line lists what the route's declaration and the handler's own source show. An error raised deeper in a
  service is not traced, so a route can answer a code that is not listed. `422` from FastAPI's own check of a body is
  listed as `invalid`.
- The model-backed routes (Ask, boards from a sentence, claim checks) have been tested against stub transports only.
  No model has been called for real in this build.

"""


def build(app) -> str:
    spec = app.openapi()
    components = spec.get("components", {}).get("schemas", {})
    from app.platform.routes import entries

    access_of = {(e.method, e.path): (e.requirement.describe() if e.requirement else None) for e in entries(app)}
    items = []
    for context, route in contexts(app):
        for method in sorted((context.methods or set()) - {"HEAD", "OPTIONS"}):
            operation = spec["paths"].get(context.path, {}).get(method.lower(), {})
            api, group = group_of(context.path)
            single = type("C", (), {"methods": {method}, "path": context.path})
            items.append((api, group, context.path, method, single, route, access_of.get((method, context.path)),
                          operation))
    order = {"Product API": 0, "Engine API": 1, "Internal routes (Brain's service)": 2, "Other": 3}
    items.sort(key=lambda r: (order[r[0]], r[1], r[2], r[3]))
    counts = {"p": sum(1 for r in items if r[0] == "Product API"), "e": sum(1 for r in items if r[0] == "Engine API"),
              "i": sum(1 for r in items if r[0].startswith("Internal"))}
    out = [HEAD.format(total=len(items), product=counts["p"], engine=counts["e"], internal=counts["i"])]
    current_api = current_group = None
    for api, group, path, method, single, route, access, operation in items:
        if api != current_api:
            out += [f"## {api}", ""]
            current_api, current_group = api, None
        if group != current_group:
            out += [f"### {group}", ""]
            current_group = group
        out += block(single, route, access, components, operation)
    return "\n".join(out).rstrip() + "\n"


def main(argv: list[str]) -> int:
    text = build(load_app())
    if "--stdout" in argv:
        sys.stdout.write(text)
        return 0
    if "--check" in argv:
        current = TARGET.read_text() if TARGET.exists() else ""
        if current != text:
            print("docs/API.md is out of date: run `uv run python -m scripts.write_api_doc`")
            return 1
        print("docs/API.md is current")
        return 0
    TARGET.write_text(text)
    print(f"wrote {TARGET.relative_to(ROOT)}: {text.count('#### ')} routes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
