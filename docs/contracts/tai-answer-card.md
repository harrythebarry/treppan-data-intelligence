# The answer card, for TAI and for any other place that shows one

TAI asks the data engine, shows the card it gets, and keeps a reference. It never writes a figure itself.

## Three rules

1. **Shown unchanged.** The value, label, note, sign-off and source are shown as they came. TAI may put words of its own before
   or after the card, with no figure in them: it does not restate, round, add up or compare.
2. **The reference is kept, not the card.** A chat message, a history, a notification or a log stores the reference below. To show
   the card again, read it again by its id, as the person looking: their access may have changed, and then the engine says so.
3. **Only `spoken` is read aloud.** It is written by code, from names and directions. It holds no figure, because others in the
   room may hear it.

## Asking

`POST /brain/data/v1/ask` as the person signed in, with an `Idempotency-Key`:

```json
{"question": "What are receivables outstanding for Treppan Tower?", "context": {"filters": {"project": "Treppan Tower"}}}
```

- `200`: the card. `202`: `{"id", "status": "working"}`; read `GET /brain/data/v1/ask/answers/{id}` until it is `200`.
- With `Accept: application/x-ndjson`, one JSON object a line: `stage`, `partial` (checked words, shown while waiting), `wait`,
  then one of `answer` (`{"type": "answer", "answer": card}`), `error` (`{code, detail, current}`) or `working`.
- No answer: a problem (`application/problem+json`) whose `detail` says why in plain words and whose `current.options` are questions that
  do have one. Offer those; do not answer the question in another way.

## The card

| Field | What it is |
|---|---|
| `id` | 26 letters. The answer belongs to the person who asked |
| `route` | `certified`, `composed` or `exploratory` |
| `label` | The route in words; always shown: "Certified KPI", "Composed from catalogue measures", "Exploratory, not certified" |
| `title`, `value`, `note` | The figure's name and place, the figure as the finance screens write it, and one line: how it moved, what it covers, as of when |
| `signoff` | `{state, label}`: "Certified" only when finance signed the KPI off. Shown beside the route, which is a different thing |
| `source` | `{owner, definition, formula}` of a KPI |
| `kpi`, `slice`, `period`, `asOf`, `load`, `within` | What was read. `within`: the companies "Group" means for this person |
| `figure` | `{value, prev, change, compareLabel, unit, trend}`, for drawing |
| `kind` | `figure`, `change`, `why` (how it moved, without a reason), `definition` (no figure) or `answer` (the planner's) |
| `paragraphs`, `caveats`, `tables` | A planned answer's checked words and code-written rows. Every caveat is shown |
| `options` | Follow-up questions |
| `widget` | The tile that draws this figure, to add to a board or put an alert on. Exploratory answers have none |
| `spoken` | The line to read aloud |

A value that is empty (`""`) means the answer is in `tables`.

## The reference

`GET /brain/data/v1/ask/answers/{id}/reference`:

```json
{"type": "data.answer", "id": "qhzvbnmwertyuioplkjhgfdsaz", "title": "Receivables outstanding, Treppan Tower", "route": "certified",
 "spoken": "Receivables outstanding for Treppan Tower: up on the last load. Certified by finance."}
```

It holds no figure and no digit (`engine/tests/ask/test_answers.py::test_no_spoken_line_or_reference_holds_a_figure` checks it for every KPI).
A shared reference opens nothing for somebody else: they get `not_found` and may ask the question themselves.
