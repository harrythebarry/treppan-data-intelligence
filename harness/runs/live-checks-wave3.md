# Wave 3: what was checked on the running stack

## First half: Data Lens, Databoards, Data admin and sources (15 December 2026)

One fresh lane with every migration to 022, devbrain, a separate worker, no model keys, sample ledger.

| Check | Result |
|---|---|
| Every module's list as nine people | Open or refused as the role says: Data Lens for CFO, CEO, finance manager and receivables; loads for finance manager and data administrator; the audit for CFO and data administrator |
| Sign off a KPI | Data administrator refused, CFO succeeds; the finance overview and the KPI list then say certified |
| Switch to an earlier load and back | Receivables refused, finance manager succeeds; receivables overdue moves and returns to the same figure |
| Delete a board and restore it | Listed for the data administrator, not for another person; restored by the administrator; opens for its owner only |
| Two businesses' revenue tiles | Two different figures for the CFO; refused for receivables at Development |
| Screens | CFO, finance manager, data administrator, receivables and department head, across light, dark and 390 px (not every screen in every mode) |

Not checked: "from a sentence" and "shape" with a real model; accepting a mapping on the running app.

## Second half: Datarooms, Evidence, Ask with search and MCP (16 December 2026)

One fresh lane on the final code, devbrain, a separate worker, no model keys, sample ledger. Run over HTTP as nine people.

| Check | Result |
|---|---|
| One figure three ways (Ask, MCP, evidence sheet), two KPIs, as CFO and receivables | The same value each time; receivables sees Development only |
| An answer posted to a room by its id | Members see the card; nobody else can open the answer |
| A room from opened to closed, with two people agreeing | Closes with its decision; deleting it is refused; search finds it for members only |
| Its task | Raised in Brain by the worker; a team member and sales get 404 |
| The task marked done in Brain | A case opens by itself; the owner cannot judge it, an override needs a reason, a decided case stays decided |
| Packs of a case, a decision and a figure | Real PDFs; closed to another person; the CEO may not export one |
| The audit, read by the data administrator | None of the three amounts searched for appears |
| A claim made from a room message (run by datarooms on its own lane) | Opens only for its claimant and for members who may read the message; gone when it is deleted or the member is removed |
| Screens | CFO in light, receivables at 390 px in dark, team member in dark: no errors in the console |

Found and fixed at this gate: a pack headed "Group" over one company's figure; a restored database with no planner
statistics ran into the time limit, and the app blamed the question; the status said a model was ready when the rule on
real data forbids it; a data administrator could see and restore a private claim.

Not checked: any answer, claim or explanation from a real model; a real microphone; claims from a meeting on a running stack.
