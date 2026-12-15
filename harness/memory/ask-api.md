# Ask API (engine modules `app/modules/ask`, `app/modules/search`, `app/mcp`)

For `datarooms` (the private Ask in a room, an answer posted), `evidence`, `databoards`, TAI and whoever connects an
assistant. Written by `ask-mcp`. The code is the source of truth.

## Rules that bind callers too

1. **Code first.** A question that names one KPI, a place and a period is answered by code as the asker, with no model, even
   where one is set up. Every word has to be accounted for; a doubt is sent back with questions that do have an answer.
2. **One place decides what a model may see**: `app/modules/ask/egress.py`, asked by `app/ai.py` before every send. Call a
   model only through `app.ai.AzureModels`; a test fails when any other file can reach one. A refusal is
   `data_unavailable` ("The model is not available for this data.") and is a `ModelUnavailable`, so do without.
3. **An answer belongs to who asked.** Anybody else's id is `not_found`. It is read again only while the asker's access
   covers what it was computed from.
4. **Keep the id, not the card.** The id is letters only; `cards.reference(card)` is what may be stored elsewhere.

## Call from another module (import lazily)

```python
from app.modules.ask import egress, service as ask

ask.card_for_room(actor, answer_id)   # {"card": {route, title, value, note, widget?}, "kpi"?, "slice"?, "reads": {domain: rows}}
                                      # only an answer this person asked; `reads` is {} for a definition
ask.ask(actor, question, context, key=...)   # the stored row; then ask.wait(actor, row, seconds) -> card | None (working)
ask.answer(actor, answer_id)          # one's own card, or None while it is being worked out
ask.suggestions(actor, context)       # questions that get an answer for this person here
ask.tiles_from_sentence(actor, text)  # {tiles: [{widget, kpi, slice, title}], missed: [...]}: code alone, no model
ask.board_from_sentence(actor, text, key)    # boards' designer: {job, status}. Needs the model
egress.model_ready()                  # whether a question may go to a model now: set up, allowed for this data, not off
```

`context`: `{board?, widget?, room?, case?, filters?: {period, company, project}}`. It lends the figure, place and period the
words leave out; the question's own words win. A room is read with `rooms.ask_context`, a case with `evidence.case`, as the
asker, so a page they may not open lends nothing.

An answer that is refused raises `DataError` with `current = {"options": [questions that do have an answer]}`.

## Routes (`/api/data/v1`)

```
POST /ask {question, context?}        Idempotency-Key. 200 card | 202 {id, status: "working"} | a problem with current.options
                                      Accept: application/x-ndjson streams lines: stage, partial, wait, then answer | error | working
GET  /ask/suggestions?board=&widget=&room=&case=    {items: [question]}
GET  /ask/answers/{id}                200 card | 202 working
GET  /ask/answers/{id}/reference      {type: "data.answer", id, title, route, spoken}: no figure in it
POST /ask/tiles {sentence}            the tiles a sentence names
GET  /search?q=                       {items: [{type: kpi|board|signal|lens|room|case, id, title, detail?, ask?}]}
POST /mcp                             docs/contracts/mcp.md
```

The card is in docs/contracts/tai-answer-card.md.

## Adding words

`app/modules/ask/words.yaml`: how people name each KPI. Add a word only when every figure it would let through is the right
one, and add the question to `tests/ask/test_match.py`. A new KPI in the registry needs a row here, or a test fails.

## Settings (env, every default is the closed one)

- `ASK_CERTIFIED_ONLY` (false): the model is off everywhere (Ask, boards from a sentence, shaping a page), even when one is set up.
- `ASK_APPROVED_LOCAL_MODELS` (`[]`): model names on `MODEL_GATEWAY_URL` that run on our own machines. On real data nothing
  else is called.
- `ASK_ASSISTANT_IS_LOCAL` (false): on real data the MCP hands out no figure until this is true.
- `ASK_WAIT_SECONDS` (100): how long a stream, or an assistant, is kept waiting for the planner.
