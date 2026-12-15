# Front end

React 19, TypeScript, Vite, TanStack Query, Zod and ECharts. Every response is checked against a Zod schema in `src/lib/contracts.ts`, so a change to the API contract shows up as a `response_contract` error, not a wrong screen. The browser formats figures but never computes them.

## Run

```bash
cd frontend
npm ci
SYNCRA_API_TARGET=http://127.0.0.1:8010 npm run dev    # Vite on 5180, /api proxied to the target
```

## Design

A bento workspace in the style of the 21st.dev community components. It is built on the shadcn and Radix pieces already in `components/ui`; no 21st.dev source is used.

- **Tokens.** These are at the top of `styles.css`, with dark mode under `[data-theme="dark"]`.
  - Zinc neutrals and one indigo accent (`--primary`).
  - Good, bad and warn tones.
  - The chart palette, which `FinanceChart` reads at draw time.
- **Shell.** The sidebar is grouped (Analyse, Ask, Act, Data) and collapses to an icon rail. The top bar has a breadcrumb, and the main panel is inset.
- **Stat cards.** `FigureTile` shows:
  - the figure, counting up to the exact value the server sent (`ui/motion.tsx`; no count under reduced motion);
  - the change as a badge, with the sign-off beside it when it is not settled;
  - a sparkline of the tile's `trend`, with an unfinished month dashed.

  The actions (Source, Explain, Pin, Raise task, Open room) sit in a menu (`ui/dropdown-menu.tsx`).
- **Grid.** Stat cards balance in rows (`tileColumns`: six cards make two rows of three). Charts sit on a twelve-column bento grid (`bentoSpans`): pairs split 6/6, or 8/4 beside a donut, pie or treemap.
- **Scope bar.** `Filters.tsx` provides:
  - a period picker (presets, years, quarters, months and a custom range);
  - pill selects for the comparison and for business, entity and project;
  - a "Filter" command menu that adds dimension filters as removable tokens.

## Where things are

| Path | What it does |
|---|---|
| `pages/FinancePage.tsx` | The nine standard views, with the page filters and the PDF and Excel exports |
| `components/DashboardView.tsx` | One renderer for any rendered dashboard: sections, `FigureTile` (stat card), `FigureChart` (chart card), `FigureMenu` (actions), `bentoSpans`, `tileColumns`. Used by the standard views, the studio, My dashboard and rooms |
| `components/FinanceChart.tsx`, `lib/chart.ts` | Chart kinds: bar, column, stacked, waterfall, combo, line, area, donut, treemap, heatmap and table. A click passes the point and where it landed |
| `components/PointMenu.tsx` | What a click on a chart point (or a table row) offers: drill down to the suggested level, break down by another dimension, show only that value on the page (a period for a month or quarter), or see the transactions |
| `components/DashboardView.tsx` (`FigureChart`) | Drill-down in place: each level is a chart specification from `POST /charts/drill`, kept in a stack with a breadcrumb and "Up one level". The month or quarter switch re-renders the specification through `/elements/render` |
| `components/Filters.tsx`, `lib/slicing.ts` | The filter bar. It shows the filters the rendered dashboard's `controls` list, with how many figures each narrows. The period picker has presets, years, quarters and months; "Compare with" appears when a tile is a flow. Chips show filters set by a drill and filters the view set aside. `forElement` gives each figure the page filters it was drawn with |
| `components/SourcePanel.tsx`, `lib/drill.ts` | Definition, layer-by-layer breakdown, transactions, CSV and SQL for any figure |
| `components/Actions.tsx` | Source, Explain, Pin, Raise task, Open room on every figure |
| `pages/DashboardStudioPage.tsx` | Dashboards from a prompt: templates, instructions, revisions, what was left out |
| `pages/MyDashboardPage.tsx`, `components/PinDialog.tsx` | Pins on named pages, thresholds and alerts |
| `pages/TasksPage.tsx`, `components/TaskDialog.tsx` | The task board, task history across loads, raising a task from a figure |
| `pages/RoomsPage.tsx`, `components/RoomDialog.tsx` | The shared figure, the thread, and the private side panel |
| `pages/AskPage.tsx`, `pages/ReportsPage.tsx`, `pages/BriefPage.tsx` | Model-backed pages. Each says plainly when no model is configured |
| `pages/DataPage.tsx`, `components/DataPanels.tsx` | Loads, KPI catalogue, controls, Watch, model endpoint |
| `lib/workspace.tsx` | Page filters live in the URL: `business`, `entity`, `project`, `period`, `date_from`, `date_to`, `compare` and any `where.<dimension>` |
| `lib/persona.ts` | The chosen person, sent as `X-Syncra-Persona` and the `syncra_persona` cookie |
| `lib/jobs.tsx` | Background job tracking: submit with an idempotency key, then SSE plus polling |
| `lib/format.ts` | AED, percent, days, dates in Asia/Dubai, international grouping |

## Tests

```bash
npm test                 # unit tests
npm run build            # type check and production build
npx playwright test      # against the running app on 5180 and API on 8010
SYNCRA_SCREENSHOTS=1 npx playwright test e2e/screenshots.spec.ts   # every page, light and dark, 1440 and 390 wide
```

`e2e/finance.spec.ts` runs against the real backend; `e2e/actions.ts` opens a figure's actions menu. `e2e/ai-contract.spec.ts` uses route fixtures for Ask, the studio and the brief, because they need a model. Screenshots go to `artifacts/screenshots/` at the repository root.
