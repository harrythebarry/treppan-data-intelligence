# Left over, and who takes it

Raised by an agent in a path it did not own, or seen at a gate. Remove a line when it is done.

| What | Who |
|---|---|
| A figure's menu on the finance screens offers only Source and Explain: add alert, lens, watch, raise task | e2e |
| Retire the old engine routes `/api/v1/tasks*`, `/lenses*`, `/findings*`, `/rooms*` once nothing calls them | orchestrator |
| A source-change signal shows "Breached" on its KPI; it is a change in a source, not a breached line | e2e |
| At 390 px, short pages such as My alerts leave a gap above the heading | e2e |
| `/data` without the last slash: check it redirects behind the real web server (nginx has only `/` and `/data/`) | e2e |
| KPI owners are team names ("Treasury"): Brain needs to say who they are | handover (for Brain) |
| Brain has no route listing the members of a department or company, so a board's audience counts only known people | handover (for Brain) |
| Excel exports have no section headings; the exporter's name sits in the load label | orchestrator |
| Brain: a route to change or reopen a task's status; "Reopen" only asks the owner today | handover (for Brain) |
| Brain: call `PUT .../evidence-description` for tasks made from meetings and `POST /meetings/{id}/claims:check` once minutes are ready | handover (for Brain) |
| Brain: say who heads an owner's department; the project lead reviews until then | handover (for Brain) |
| Claims from a meeting and creating a playbook were never run on a running stack | e2e |
| `/evidence/tracked` as a watcher without the Evidence part: no row may open a page that answers 404 | e2e |
| `ASK_CERTIFIED_ONLY` switches the model off for Ask only: make it hold for the boards designer too, which can then use `ask.tiles_from_sentence` | orchestrator |
| A figure's menu and the side pane should pass the page's filters to Ask | e2e |
| Response buffering off for `/ask` on Brain's own gateway in production (the local nginx and the data proxy already stream) | handover |
| `ASK_APPROVED_LOCAL_MODELS` must be set at install, or no model is used on real data | handover |
| A room whose owner lost access cannot be handed over by anybody: let the data administrator hand it over without reading it | orchestrator |
| The mocks let a proposer agree with their own decision, and put a member back with no access check; the engine does neither | e2e |
| `LineChart` cuts the first letter of its axis labels at 390 px | e2e |
| A claim check in a room reads only the room's own place | orchestrator |
| Brain: give the next date of a meeting series; the owner types it today | handover (for Brain) |
| Live with a real model: a claim check from a room, a composed answer, a board from a sentence (needs the user's go-ahead) | handover |
| The finance Ask page (`/data/ask`) says no model is set up and shuts its box, while Ask in the top bar answers certified questions without one: make both the same Ask | e2e |
| A closed room says "Closed · filed" beside "Not filed yet" | e2e |
| After a reviewer accepts a case with a reason, the task's gate still says "Open" and the room still says "Awaiting evidence" | orchestrator |

## A figure backed only by a document (from datarooms, wave 3)
A room message or decision whose figure is backed only by a named document is read by every member of the room. Nothing
records which domain a document belongs to, so no level can be applied. For Fakhruddin to confirm: either this is accepted,
or a person attaching a document must name its domain. `handover` lists it among the open decisions.
