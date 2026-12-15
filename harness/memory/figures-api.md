# Figures, access and Home API (engine modules)

How a module reads a figure, asks who may see what, and adds to Home. Written by `figures-access`. The code is the source
of truth: `engine/app/modules/{figures,access,home}/service.py`. Kernel parts (actor, errors, writes): `kernel-api.md`.

## The one rule

**Read figures only through `app.modules.figures.service`.** It adds slices, units, the tracked exception and the app's
shapes. You no longer need to check levels before `run_request`, `drill` or `execute_query`: both the compiler and the
SQL boundary check the current actor themselves, so every API, job and export is covered. `gate_measures`, `gate_views`
and `checked` are gone.

What the boundary does, for the **current actor** (`acting_as(actor)` to read as somebody else):

- A level applies only where its role is held. Each domain is read with its own rows, a request over several domains with
  the rows all of them cover, and SQL with the domains of the views it names. No rows: `out_of_scope` (403).
- `scope=` can only narrow. A job running for a person is checked as that person; only system actors are exempt.

What you must still do:

- Wrap anything that leaves the app in `with at_level("export"):` (`app.modules.figures.domains`), and check again when a
  job renders it and when it is downloaded: `results.require_visible(row, minimum="export")`.
- Never read `analytics.*` through `analytics_connection` for figures or customer and vendor names: that applies rows, not
  levels. Use `execute_query`, or pass `rows_open(actor, domains_of_views([...]))` as the scope.
- Check a domain with `actor.at_least(domain, "view")` or `rows_open(actor, domains)`. `actor.level()` and `actor.scope` are
  summaries: never decide with them.
- Store a result? Show it only when `results.row_visible(row)`. Add `computed_scope` and `computed_reads` and their triggers
  (migrations 014 and 015); they fill themselves. If the rows are computed inside the insert's own transaction, write
  `results.stamp_reads()` yourself. A row with no domains recorded opens only for somebody who sees every domain at the group.
- Catch `out_of_scope` **per item** in a list or page, and show the rest.
- Run as a system actor only to compute, in the smallest block, and return nothing from it the person could not read.
- A new route needs a line in `tests/access/test_every_route.py`; the test fails without one.

```python
from app.modules.figures import service as figures

figures.figure(actor, "AR_OPEN")                         # slice "Group": all the actor's access covers
figures.figure(actor, "AR_OPEN", "Treppan Tower", load=None, period=None)
figures.sees(actor, "AR_OPEN", "Treppan Tower")           # bool; without a slice: is it visible anywhere
figures.kpis(actor); figures.kpi(actor, id)               # definitions, no figure
figures.widgets(actor); figures.widget(actor, id)         # definitions with `visible`, no figure
figures.widget_data(actor, id, {"period", "company", "project", "cross", "compare": "last_year"})
figures.transactions(actor, kpi, slice, limit=20)         # rows behind a figure
figures.figure_evidence(actor, kpi, slice)                # definition, load, sign-off, rows, around, hiddenCount
figures.export_widget(conn, actor, id, filters)           # CSV, watermarked, audited; inside `write(...)`
figures.dimensions(actor)                                 # slicer choices within the access
figures.active_load(); figures.present_load(pub)          # the load row; its Load shape
```

`figure` answers `{kpi, slice, value, prev, trend, load, target?, unit, period, asOf, change, compareLabel, within}`.

- Numbers are JSON numbers, or null where the records give none. Never subtract `prev` yourself: use `change`.
- `slice` is `Group`, a business, a legal entity or a project, by name or code; accents and case do not matter. A slice
  the actor does not **wholly** cover is refused, so a figure never appears under a name wider than its rows.
- `within` names what a `Group` figure was cut to. Show it wherever you show the figure.
- `period` defaults to year to date for a flow and to none for a balance.

Refusals are `DataError`: `out_of_scope` (403) or `not_found` (404). When drawing for several people, compute per person:
pass each one's actor (`people.actor_for_person(id)`); never reuse one person's answer for another.

## Levels

| Level | Opens |
|---|---|
| `none` | nothing |
| `tracked` | one current number, for a task the actor owns, raised or watches, on that task's slice. No trend, earlier figure, other period or load, chart, rows or export |
| `view` | figures, charts, and rows when every domain of the row's view is open too |
| `export` | the same, and CSV export |

Every catalogue measure has one of the nine domains in `engine/context/domains.yaml`. **A new measure needs a line there**;
`tests/figures/test_domains.py` fails without one, and at run time the measure is refused.

## A closed tile, chart or table on a dashboard

`GET /api/v1/dashboards/standard/{id}`, `GET /api/v1/dashboards/{id}/render` and export captures answer 200 with every
element in place. One outside the person's access carries `closed`; an open one has **no** `closed` key. Test that key, never
`value === null` (an open figure can be null too).

```jsonc
// tile: every field of an open tile (id, label, definition, unit, format, owner, signoff, ...), with
{"closed": {"reason": "out_of_scope", "label": "Outside your data access"},
 "value": null, "compare": null, "trend": null, "query_id": null, "period": null, "as_of": null, "as_at": null,
 "not_filtered_by": [], "request": {...}, "spec": {...}}
// chart, and table (the same shape with kind "table"): id, title, kind, x, y, series, line, unit, measures, spec, and
{"closed": {"reason": "out_of_scope", "label": "Outside your data access"},
 "note": "Outside your data access.", "drill": null, "time_grains": [], "not_filtered_by": [],
 "period": {"preset": null, "label": null, "date_from": null, "date_to": null},
 "data": {"closed": true, "columns": [...], "column_metadata": {...}, "rows": [], "row_count": 0,
          "query_id": null, "query_ids": [], "executed_queries": [], "request": null, ...}}
```
Draw the title and the words of `closed.label`; offer no source, explain, drill or export on it.

- `POST /elements/render`, `/charts/drill` and `/metrics/query` ask for one thing, so they answer 403 `out_of_scope`.
- `POST /drill`: where the figure is open and its rows are not, `rows_closed: true`, `row_total: 0`, `rows.closed: true`.
- Pins and rooms: `rendered: null` and the reason in `error`. Tasks: `closed: true`, the three values and `progress` null.
  A `tracked` owner, raiser or watcher gets raised, now and target, and an empty `history`.
- Controls without the domains: pass or fail stays, the three amounts are null, `closed: true`.
- `GET /jobs/{id}`, a message or a report revision no longer covered: no result, `hidden: "out_of_scope"`, or 403.

## Registries (call once, at import of your module's `service.py`; the same name again replaces)

```python
figures.register_around("rooms", source)      # (actor, kpi, slice) -> ([{kind: room|case|task|meeting, id, title}], hidden_count)
access.register_tracked("tasks", source)      # (actor) -> [{id, kpi, slice, owner, raiser, watchers}]
home.register_module("rooms", source)         # (actor) -> {count, label, headline}; boards | lens | rooms | evidence
home.register_followed("boards", source)      # (actor) -> widget ids, already cut to what they see
home.register_needs("rooms", source)          # (actor) -> [{id, module, title, detail, due, urgent, to}]
home.register_daily("lens", source)           # (actor) -> [{id, kind, tone, text, to, severity, canAct}]
home.register_counts("lens", source)          # (actor) -> {alerts, watches}
```
(`access` is `app.modules.access.service`, `home` is `app.modules.home.service`.)

- Cut every answer to the actor yourself. In `around`, count what they may not open in `hidden_count`; never name it.
- `to` must be a page that works today. Home strips figures from your words; do not rely on it, write none.
- Daily shows five at most: `severity` 0 first, then `canAct`, then tone.

## Widgets

`di.figures_widgets` holds the library, built from the engine's views and templates on first use. It is **not** rebuilt
when the catalogue changes. Ids are stable (`w-free-cash`, `w-receivables-collections-by-project`); `w-tracked-<task id>` is
made per person and never stored. A group with no value reads "No project", "No unit". A filter that cannot apply is said in `note` ("Not narrowed by project").

## Access

`GET /access/me` gives the app `role.levels`, `role.parts`, `tracked`, `scope`, `ownRole`, `previewing`.

- `levels` is the highest level held anywhere and `scope` every place held: summaries for the screen. `opens` says where each
  domain is open at View (`"*"`, grants, or `[]`).
- A position wider than its role's `reach`, an unknown role or an unmapped place grants nothing.
- A part is open when a role grants it **or** the Brain permission for it is held; effective access says which in
  `openedBy` (`{part: ["role", "brain"]}`).
- Use `needs("boards")` and the like on routes (kernel-api.md); never compare role ids.

## Tests

`from tests.access.conftest import access_hooks, as_brain  # noqa: F401` in your `conftest.py`: the kernel's preview tests reset
the hooks, and without `access_hooks` your tests run with nobody holding a level. `as_brain("hana", "GET", path)` signs one of
devbrain's people in. Compare figures with the `oracles` fixture, and check the JSON type too: `Decimal(str(x))` hides an
amount sent as text.
