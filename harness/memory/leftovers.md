# Left over, and who takes it

Raised by an agent in a path it did not own, or seen at a gate. Remove a line when it is done.

| What | Who |
|---|---|
| `/data` without the last slash: the redirect is written in `deploy/web/nginx.conf` and `nginx.local.conf` but was never run (no Docker or nginx here). On the first real start: `curl -I <address>/data` gives 302 to `/data/` | handover |
| KPI owners are team names ("Treasury"): Brain needs to say who they are | handover (for Brain) |
| Brain has no route listing the members of a department or company, so a board's audience counts only known people | handover (for Brain) |
| Brain: a route to change or reopen a task's status; "Reopen" only asks the owner today | handover (for Brain) |
| Brain: call `PUT .../evidence-description` for tasks made from meetings and `POST /meetings/{id}/claims:check` once minutes are ready | handover (for Brain) |
| Brain: say who heads an owner's department; the project lead reviews until then | handover (for Brain) |
| Response buffering off for `/ask` on Brain's own gateway in production (the local nginx and the data proxy already stream) | handover |
| `ASK_APPROVED_LOCAL_MODELS` must be set at install, or no model is used on real data | handover |
| A claim check in a room reads only the room's own place, and no other: known limit | handover (known limits) |
| Brain: give the next date of a meeting series; the owner types it today | handover (for Brain) |
| Live with a real model: a claim check from a room, a composed answer, a board from a sentence (needs the user's go-ahead) | handover |

## A figure backed only by a document (from datarooms, wave 3)
A room message or decision whose figure is backed only by a named document is read by every member of the room. Nothing
records which domain a document belongs to, so no level can be applied. For Fakhruddin to confirm: either this is accepted,
or a person attaching a document must name its domain. `handover` lists it among the open decisions.
