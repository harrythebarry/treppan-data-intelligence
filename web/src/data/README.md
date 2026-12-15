# Data Intelligence app (`src/data`)

The Data Intelligence application: its own route tree at `/data/*`, now built standalone from `web/` and served on Brain's
origin under Brain's sign-in (`docs/ARCHITECTURE.md` in the repository root is binding; `web/README.md` says how to run it). This folder is the **frame and the shared
parts**; the four module agents build Databoards, Data Lens, Datarooms, Evidence (and Admin) on top of it.

- **Real mode by default.** The HTTP repositories are used whenever the app is not in mocks mode, talking to
  `/brain/data/v1` (the product API) with Brain's bearer token. The in-memory sample data (`src/features/data/mock`)
  runs only when `VITE_DATA_MOCKS=1` is set on purpose (tests, design work); the top bar then says "Sample data, not
  connected". Demo data never stands in for a real API silently.
- **Run it:** `npm run dev` in `web/` (port 5195; development sign-in lists devbrain's people), or
  `VITE_DATA_MOCKS=1 npm run dev` for the sample data with no backend.
- **Look:** Brain's layout (sidebar, top bar, page) in the Decision-Intelligence theme (indigo accent, zinc
  neutrals, Inter), compact density. All styles are in `styles/data.css`, scoped under `.di-app`, classes prefixed
  `di-`. Use the classes there; never a hex value in a component; charts use `--series-*` / `--chart-*`.

## Who owns what

| Folder | Owner | Notes |
|---|---|---|
| `src/data/boards/` | Databoards agent | Replace the placeholder `index.tsx`; keep `export default function BoardsModule()` |
| `src/data/lens/` | Data Lens agent | Signals, lenses, My alerts, My watches |
| `src/data/rooms/` | Datarooms agent | |
| `src/data/evidence/` | Evidence agent | Cases, tracked tasks, playbooks |
| `src/data/admin/` | Admin agent | Roles × domains, effective access, recently deleted, audit |
| everything else in `src/data/` and `src/features/data/` | foundation | Change only by agreement |

A module agent **may also** add methods to its own repository contract and both implementations:
`src/features/data/<module>.repository.ts`, `mock/<module>.ts`, `http/<module>.ts` (Boards → `boards`, Lens →
`lens`, Rooms → `rooms`, Evidence → `evidence`, Admin → `access`). Add a test in `mock/mock.test.ts` style for every
new write (audit, soft delete, records). Keep `types.ts` additive: add fields or types, do not rename.

## Routes

`DataApp.tsx` mounts each module lazily at `<module>/*` behind `ModuleRoute` (persona lacks the module → an access
message; My alerts / My watches always open). **A module owns its sub-routes**: its `index.tsx` renders its own
`<Routes>`, relative to its base:

| Module | Addresses |
|---|---|
| Home | `/data` (`home/HomePage.tsx`) |
| Databoards | `/data/boards`, `/data/boards/templates`, `/data/boards/:id` |
| Data Lens | `/data/lens`, `/data/lens/lenses`, `/data/lens/alerts`, `/data/lens/watches`, `/data/lens/:signalId` |
| Datarooms | `/data/rooms` (`?view=department` or `closed`), `/data/rooms/:id`; `?open=figure`, `signal`, `case` (`&case=<id>`) or `blank` on either opens "Open a Dataroom" (`openRoomPath`); the widget menu's "Open a Dataroom" goes there |
| Evidence | `/data/evidence`, `/data/evidence/tracked`, `/data/evidence/playbooks`, `/data/evidence/:id`, `/data/evidence/tasks/:ref` (a task's page; its owner, raiser and watchers open it without Evidence rights) |
| Admin | `/data/admin` (roles and access), `/data/admin/people`, `/data/admin/who`, `/data/admin/deleted`, `/data/admin/audit` |

Anything else under `/data` goes Home. Build links with `dataPaths` (`paths.ts`): ids only, never a figure.

## Adding a page

```tsx
// src/data/rooms/RoomPage.tsx
export function RoomPage() {
  const { id = '' } = useParams();
  const { rooms } = useRepos();
  const room = useDataResource(`room:${id}`, () => rooms.get(id));
  usePageTitle(room.data?.title ?? 'Room');            // crumb + document title; names only, never a figure
  if (room.error) return <main className="di-main"><div className="di-page"><AccessLock /></div></main>;
  return (
    <main className="di-main" id="di-main">
      <div className="di-page">…</div>
    </main>
  );
}
```

A page is `<main className="di-main">` with `<div className="di-page">` inside. A page with a left panel (the boards
list, the signals filters) puts `<nav className="di-panel">` before `<main>`; a right pane is
`<aside className="di-side">` after it (see the prototype).

## The public API

### Repositories (`src/features/data`)

- `useRepos()` (`src/data/context.ts`) → `{ boards, lens, rooms, evidence, access, ask, figures, home, kind }`.
  Contracts: `*.repository.ts`. Every write is async. Updates and deletes take the `version` you last read.
- **Deletes are soft** and answer `SoftDeleted { type, id, restoreUntil }`; each type has a `restore…`. Records refuse
  deletion with `DataError` `is_record` (closed room, recorded decision, decided case); a room with a proposed
  decision refuses with `has_decision`.
- **Errors** are `DataError` with a `code` (`errors.ts`): `out_of_scope`, `needs_reason`, `has_decision`,
  `last_page`, `is_record`, `version_conflict` (`.current` holds the object as it is now), `not_owner`,
  `figure_in_title`, `needs_target`, `needs_evidence`, `not_found`, `forbidden`, `unauthenticated`,
  `data_unavailable`, `invalid`, `network`. `describeError(e)` gives the sentence; `isDataError(e, code)` tests.
- The mocks audit every create, update, delete and restore (`access.audit()`), wait 120-250 ms per call, and keep
  one store per app session (a reload starts again from `mock/seed.ts`).

### Reading: `useDataResource` (`src/data/useData.ts`) over `useResource` (`features/data/useResource.ts`)

```ts
const list = useDataResource('lens:alerts', () => lens.alerts());   // { data, error, loading, reload, mutate }
await list.mutate((cur) => cur?.filter((a) => a.id !== id) ?? [], () => lens.removeAlert(id, version).then(() => undefined));
```

- Keys are scoped to the previewed persona automatically. Same key = one request, shared.
- `mutate(next, write)` shows `next` at once; a failed `write` puts the old value back and rethrows (show it with
  `toast.error(e)`).
- Every successful write reported by the repositories revalidates everything on screen; window focus does too.
  `invalidate(prefix)` / `revalidateAll()` exist for anything else. Shared keys already in use: `boards`, `kpis`,
  `dimensions`, `widget:<id>`, `widget-data:<id>:<filters>`, `lens:alerts`, `lens:watches`, `lens:subscriptions`,
  `lens:lenses`, `home:*`, `evidence:playbooks`, `lens:signals`, `widgets`, `figure:<kpi>:Group`, and Databoards'
  `board:<id>`, `boards:*` (`boards:templates`, `boards:library`, `boards:deleted`, `boards:drill:…`). A board's
  `following` / `followers` are answered for the reader (following is per person).
- A lens drawn on its KPI: `LensKpi` (`src/data/lens/LensKpi.tsx`: `<LensKpi lens={lens} />`, reads and locks for you)
  or the pure `LensOnKpi` (`kpi`, `figure`, `goal`, `verdict`). A KPI with no lens running on it:
  `<LensKpi kpi={id} goal={{ op: 'none' }} verdict="not_running" caption="…" />`. A lens sheet's draft: add `draft`.
  `lens.subscriptions()` is the reader's own; lens reads need "Data Lens: receive signals". An alert's "Also tell"
  must come from `lens.alertRecipients(widget, slice)`.
- `usePeople()` → `{ people, nameOf(id), personOf(id) }`. `download(filename, mime, content)` for exports.

### Who sees what: `usePersona()` (`persona/usePersona.ts`)

`{ persona, setPersona, personas, canPreview, access, me, sees(kpi, slice?), canExport(kpi), can(part), mayUse(module), isAdmin }`.
Hide or lock with these; never decide access yourself. The pure rules are in `features/data/access.ts` (`sees`,
`tracksFigure`, `canExport`, `can`, `mayUseModule`, `hasFigure`, `withoutFigures`). The repositories cut figures
too; on a backend the server is the real gate.

### Widgets (`src/data/widgets`)

```tsx
<div className="di-wgrid">
  <Widget widgetId="w-coll-project" filters={filters} onCross={setCross}
          extraItems={[{ id: 'up', label: 'Move earlier', section: 'On this board', onSelect: … },
                       { id: 'rm', label: 'Remove from this board', danger: true, onSelect: … }]} />
</div>
```

`Widget` loads its definition and data, draws the header (title, pills Alert on · Lens · Watching n, pin, Evidence,
⋯ menu), locks itself when the persona cannot see it, and shows `DataUnavailable` on itself only. `WidgetMenu` is the
one menu (Add to a dashboard · Set an alert · Watch with a lens · Watch conversations · Evidence · Ask about this ·
Open a Dataroom · Raise task · Export, disabled without export access), plus `extraItems`. Charts are also exported
on their own (`KpiChart`, `BarChart`, `LineChart`, `ColumnsChart`, `DataTable`, `EntitiesList`, `Checklist`,
`Sparkline`), and `fmt`, `aed`, `deltaOf`, `summarize` write figures the same way everywhere.

### Sheets (`src/data/sheets`)

`const sheets = useSheets(); sheets.open({ type: … })` with `addToDashboard`, `alert` (create, or edit with
`alertId`), `lens`, `watch` (create, or edit with `watchId`), `evidence` (`kpi`, `slice`), `raiseTask` (`widget`,
`slice`, `room`), `ask` (`question`, `context`). One sheet at a time. Your own panels use `<Sheet open onOpenChange title footer>`
(`common/Sheet.tsx`), a Radix dialog that portals into the app root (keeps the theme), traps focus and returns it.

### Common (`src/data/common`)

`Button` (`variant`: default, primary, danger, danger-solid, ghost; `size="sm"`; `on`), `Tag` (`tone`), `Card`,
`Sheet`, `ConfirmDialog` / `useConfirm()`, `useToast()` (`show(text, { undo, link, tone })`, `error(e)`; Undo lasts
10 s), `useSoftDelete()`, `EmptyState`, `AccessLock`, `DataUnavailable`, `Stale` (data date, amber when stale),
`Tabs`, `TextField` / `TextArea` / `SelectField` / `Checkbox` (`error` marks invalid), `Menu` (keyboard-first, items
with `hint`, `disabled`, `danger`, `section`).

**Every destructive action** goes through `useSoftDelete`:

```ts
const softDelete = useSoftDelete();
await softDelete({
  confirm: { title: 'Delete this board?', body: 'Followers lose it.', lost: ['3 pages', '12 widgets'], confirmLabel: 'Delete board' },
  remove: () => boards.remove(b.id, b.version),
  restore: () => boards.restore(b.id),
  done: `Board “${b.title}” deleted`,
});
```

### Layout

`usePageTitle(name)` names the page in the crumb and the document title. The sidebar (collapsible: its button or
`[`, remembered in `di-side`), top bar (search asks, Ask the data, theme in `di-theme`, bell, Preview as) and
counts are the foundation's; the counts come from `home.summary()`.

## Conventions

- Names: components `PascalCase.tsx`, one per file; hooks and helpers in `.ts` files (a `.tsx` exports components
  only: oxlint `only-export-components`). Classes `di-…`, only from `styles/data.css`; add module styles there in a
  section headed with the module's name, scoped under `.di-app`.
- **No figure in a URL, title, document title, toast, notification text or local storage.** Raise-task titles go
  through `hasFigure` / `withoutFigures`.
- Status is always in words as well as colour; every icon button has an `aria-label`; charts carry `role="img"` and a
  summary (`summarize`).
- Tests: node tests (`*.test.ts`) for pure logic and repositories (`createMockDataRepositories({ fresh: true, latency: 0, persona })`),
  jsdom tests (`*.test.tsx`) with `src/data/test/renderData.tsx` (`mountDataApp(path, persona)`, `click`, `type`,
  `press`, `settle`, `byText`). No testing library and no mocking library (CLAUDE.md). Name tests as sentences.
- Checks before handing back: `npx tsc --noEmit -p .`, `npx oxlint src`, `npx vitest run`.
- The dom tests pin `Date` to the evening of the sample data's day (`test/renderData.tsx`), so rules like "reopen within 30 days" read the same on any day.
