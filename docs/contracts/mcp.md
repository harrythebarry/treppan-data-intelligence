# The read-only MCP: how an assistant reads the figures

One HTTP route speaks the Model Context Protocol (streamable HTTP, without sessions). An assistant connects as a person,
with that person's own sign-in, and reads what that person reads in the app: the same figures, the same access, the same
refusals. It changes nothing. Code: `engine/app/mcp/`.

## Connecting

| | |
|---|---|
| Address | `https://<brain>/brain/data/v1/mcp` (Brain forwards it to the engine's `/api/data/v1/mcp`) |
| Sign-in | `Authorization: Bearer <the person's Brain access token>`, as the app sends |
| Method | `POST`, one JSON-RPC 2.0 message a request. No batches, no `GET` stream, no session id |
| `Accept` | `application/json, text/event-stream`. Brain waits longer for a caller that accepts a stream |
| Protocol | `2025-06-18`; `2025-03-26` and `2024-11-05` are answered too |

There is no service account and no API key. The engine itself takes only the short token Brain signs for one call, so an
assistant cannot reach it directly. When the person's token ends, or their access changes, so does the assistant's, on the
next call. While a role is previewed, the door is shut.

```jsonc
// POST /brain/data/v1/mcp
{"jsonrpc": "2.0", "id": 1, "method": "tools/call",
 "params": {"name": "read_figure", "arguments": {"kpi": "AR_OPEN", "slice": "Treppan Tower"}}}
```

## Tools

| Tool | Arguments | Answers |
|---|---|---|
| `list_kpis` | `domain?` | The catalogue: label, meaning, unit, owner, sign-off, and whether this person may see the figure. No figures |
| `read_figure` | `kpi`, `slice?`, `period?` | One figure, how it moved, its label, sign-off, source, as-of date and spoken line |
| `query_kpi` | `kpis[]`, `by[]?`, `slice?`, `where?`, `period?`, `limit?` | Rows computed by the catalogue's definitions, with `text` as the app writes them |
| `read_evidence` | `kpi`, `slice?` | Definition, sign-off, largest transactions and what sits around the figure. What is closed is a count |
| `ask` | `question` | One answer card (`tai-answer-card.md`), or `{status: "working", id}` after about 100 seconds |
| `read_answer` | `id` | An answer this person asked for earlier |

`slice` is a company or a project by name; left out, it is everything the person has access to, and `within` then says where
that is. `period` is an id (`last_month`, `2026-Q3`, `2026-10`) or a period as an answer writes it (`October 2026`). A balance stands at the load date; a period a figure is not kept for is refused, never ignored.

A refusal is a tool result with `isError: true` and `{code, detail, options?}`: `out_of_scope`, `not_found`, `invalid` or
`data_unavailable`. `options` are questions that do have an answer for this person.

## What an assistant must do with an answer

- Repeat a figure exactly as given, with its label (Certified, Composed or Exploratory), place, period and as-of date. Never
  work out a figure from others.
- Show an answer card unchanged, and keep its `reference`, not its figures (`tai-answer-card.md`).
- Read aloud only the `spoken` line. It holds no figure.

## Real data

An assistant hands what it reads to a language model of its own, which this engine cannot see. While the data is the sample
ledger any assistant may connect. On real data the tools that answer figures say `data_unavailable` until the operator sets
`ASK_ASSISTANT_IS_LOCAL=true`, which states that every assistant let in runs on an approved local model. `list_kpis` holds no
figure and always answers.

## The audit

Every call leaves one row in the audit, as the person: `mcp.connected`, `mcp.listed`, `mcp.read` or `mcp.refused`, with the tool, the
KPI and the place once they were recognised, and the code of a refusal. What the assistant typed is never written there. A
call that cannot be audited is not answered.
