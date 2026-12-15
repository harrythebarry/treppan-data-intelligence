# Acceptance: the last automatic run

16 December 2026, on a stack made from nothing, on the generated sample ledger (loads of 31 October, 10 November and
17 November 2026). Brain was its stand-in, devbrain. No language model, no real message and no real data were used.
33 checks ran and 33 finished without a fault.

A point marked "needs real data" is not accepted: the column says what could be seen without it. The steps to repeat each
point by hand are in the four milestone files beside this one.

Run it again: `cd web && npx playwright test` (about 18 minutes). It writes this table to `web/e2e/.output/acceptance.md`
and a picture of every page to `web/e2e/.output/pages/`.

| Point | What was checked | Result | What was seen |
|---|---|---|---|
| M1.1 | A finance user signs in once and drills from receivables to a transaction | pass | Signed in once; Receivables overdue, then Development, Treppan Tower, and the invoice SI-002149 with its customer, unit and due date |
| M1.1 | And from cash flow to a transaction | pass | Cash receipts opens to 50 transactions on the first page |
| M1.2 | The figures are the same everywhere and each shows its load | needs real data | Matching the ERP’s own reports needs the ERP extract and the finance team’s reports. On the sample ledger: the overview, the source panel and the figures API agree to the fils; the panel names the load; 8 of 8 control totals reconcile |
| M1.3 | A board built from a template is exported | pass | PDF, 430 KB. Excel, 13 KB |
| M1.4 | A board published to a department is seen only there | pass | Karim Haddad (head of Development & Delivery) opens it; receivables, the CEO and the finance manager do not have it in their lists, and its address shows receivables nothing |
| M1.5 | The sample ledger is labelled as sample | pass | “Sample data” with its date heads the finance views, Reports and the Brief |
| M1.6 | Filters, the menu on a figure, and its evidence work on a board | pass | The period changes the tile; the menu offers board, alert, lens, watch, ask, room, task and export; Evidence shows the definition, the load and the source lines |
| M1.7 | Who must not see it: no finance figure for a team member, no Databoards for the data administrator | pass | Every figure on the finance view is closed for Yousef Saleh (team member) and the figures API refuses him; Nadia Rahman (data administrator) has no Databoards in her menu, and its address and API refuse her |
| M2.1 | A shortfall is a finding on one load, a task in Brain, done on the next and verified on the third | pass | 31 October: Treppan Tower is under its collections plan; the CFO raises a task from the finding, its target filled in, owner Hana Qureshi. 10 November: still under its plan; Hana marks the task done in Brain and it reads done, awaiting evidence. 17 November: the figure reaches the target and Tracked tasks reads Verified |
| M2.2 | A lens created in the app runs on the next load and reaches its audience | pass | Made by the CFO before the first load, it found Treppan Serenique Residences, London Residences, Treppan Tower, Lake Central, Hatimi Residences, Maimoon Gardens on it. Hana Qureshi, who owns the KPI, has them in Data Lens and was told once a second load agreed: “Hatimi Residences Receivables overdue above the objective: still open” |
| M2.3 | A department-level role sees only its department’s rows and findings | pass | Hana Qureshi (Development) has 9 of the CFO’s 14 findings, her breakdown shows Development only, and Hospitality’s cash is refused |
| M2.4 | No figure is stored in a task or a notification, or sent by WhatsApp | pass | 8 notifications and 2 tasks in Brain read: names and directions, no figure. WhatsApp takes the same words; no message is really sent on this stack |
| M2.5 | Nobody receives more than five data items in a day | pass | Over the three days: rania 0, 2, 0; yusuf 0, 0, 0; omar 0, 0, 0; hana 0, 5, 0; karim 0, 0, 0; layla 0, 0, 0. Hana had 9 findings in the app; the rest are not told |
| M2.6 | Who must not see it: no Data Lens for a project lead, a team member or the data administrator | pass | Layla Khoury, Yousef Saleh and Nadia Rahman have no Data Lens in their menus; its address shows nothing, and the API refuses them signals and lenses |
| M3.1 | Someone outside a room’s scope cannot be invited or read it | pass | Inviting Karim Haddad is refused: “can’t join: their access does not cover…”; the room’s address shows him no title. Hana Qureshi joins. Omar Siddiqui, whose access covers the figure, is refused until he is invited |
| M3.2 | A message appears for other members without reloading | pass | Rania Aziz posted; it was on Hana Qureshi’s open page in 1.4 seconds, the page not reloaded |
| M3.3 | A decision cannot be recorded without evidence, and a recorded one raises its tasks in Brain | pass | Without evidence: “Attach evidence first: a decision rests on the data.”, and the API answers 422 (needs_evidence). With it, Hana agreed, the room closed and filed, and “Call every overdue buyer” is in her tasks in Brain |
| M3.4 | An Ask answer equals the same KPI on a view, with its label and source, and no figure is spoken | pass | Finance view AED 30.3M, answer card AED 30,260,991, labelled Certified, with its definition. Read aloud: “Receivables overdue for the group: down on the last load. From the catalogue, not yet signed off by finance.”. A microphone was not used: the spoken question is checked by hand |
| M3.5 | An assistant reading through the MCP gets the same figure, within its user’s access | pass | Receivables overdue, Treppan Tower: AED 4,079,822 through the MCP, as on the view, for the CFO and for Hana Qureshi; hana out_of_scope, karim out_of_scope, yousef out_of_scope |
| M3.6 | “Preview as role” shows exactly what that role sees | pass | Previewing a team member, the CFO’s menu is his (Home, Databoards, My alerts, My watches, Finance views, Ask, Reports, Brief, Brain ↗) and no finance figure shows. For 8 roles, 8 reads each gave the previewer the same answer as a person who holds the role (boards a person made for themselves are theirs, not the role’s); the CFO’s own boards and rooms are in no preview; nothing can be written in a preview. Nadia Rahman (data administrator) previewing the CFO is refused every figure, sees no amount, and reads “Figures outside your own access are left out of this preview.” |
| M3.7 | Who must not see it: no Datarooms for a team member, sales or the data administrator | pass | Yousef Saleh, Daniel Pereira and Nadia Rahman have no Datarooms in their menus, its address shows nothing and the API refuses them; Hana Qureshi is refused the roles on the Data admin page |
| M4.1 | A task marked done opens a case with a verdict and what was checked; the reviewer decides it | pass | The case opened by itself with the verdict not_yet; its owner is offered no decision; the reviewer, the CFO who raised it, asked for it again with a reason, which the case keeps, and Hana was told |
| M4.2 | A task carries a description of its evidence, and its case shows what was checked in documents and mail | pass | Hana described the evidence and marked the task done in Brain; the case says: Cannot be checked Receivables overdue, Group: the figure is under review on this load, so nothing is concluded. / Not yet supported Mail: nothing with its words since the task was raised. / Not yet supported The project’s documents: nothing with its words since the task was raised. |
| M4.3 | An evidence pack opens as a PDF with the case’s sources | pass | A PDF of 184 KB |
| M4.4 | The context around a figure lists nothing its viewer could not open | pass | Around collections at Treppan Tower: rania 2 shown, 0 hidden; hana 2 shown, 0 hidden; omar 2 shown, 0 hidden; yusuf 2 shown, 0 hidden. Karim, Yousef and Nadia, whose access does not cover the figure, are refused |
| M4.5 | A TAI data answer equals the Data Intelligence answer and leaves no figure in TAI’s memory | needs real data | TAI itself is in Brain, which this stack stands in for. What the engine gives TAI: the card reads AED 4,079,822, as the figures API; the reference TAI keeps holds no digit (“Receivables outstanding for Treppan Tower: down on the last load. From the catalogue, not yet signed off by finance.”), and opens nothing for another person |
| M4.6 | Accuracy is published against the targets | needs real data | The 150 questions come from Fakhruddin and the measurement needs the approved model; neither is here. What can be seen without them: asked by name, 44 of the 47 catalogue figures came back certified and equal to the figures API; not answered that way: CASH_CLOSING, FREE_CASH_CLOSING, RESTRICTED_CASH_CLOSING |
| M4.7 | Who must not see it: no Evidence Intelligence for a team member or the data administrator | pass | Yousef Saleh, Daniel Pereira and Nadia Rahman have no Evidence in their menus and no case in their list; a case’s address is refused |
| M4.8 | A claim is checked, a playbook is made and used, and a meeting’s statements are looked at | pass | The claim “12% at Treppan Tower” reads contradicted without a model; Karim’s playbook “Chase an overdue buyer” is on the list; the statements of a stand-in meeting are read and, with no model here, none is taken as a claim |
| Pages 390 light | Every page at 390 px, light | pass | 43 pages: no sideways scroll, nothing cut off, text contrast at least 4.5 (3 for large text), nothing in the console |
| Pages 1440 light | Every page at 1440 px, light | pass | 43 pages: no sideways scroll, nothing cut off, text contrast at least 4.5 (3 for large text), nothing in the console |
| Pages 390 dark | Every page at 390 px, dark | pass | 43 pages: no sideways scroll, nothing cut off, text contrast at least 4.5 (3 for large text), nothing in the console |
| Pages 1440 dark | Every page at 1440 px, dark | pass | 43 pages: no sideways scroll, nothing cut off, text contrast at least 4.5 (3 for large text), nothing in the console |

## Not covered by this run

- The Docker stack and its nginx: there is no Docker daemon on the machine that ran this.
- Anything a language model writes: composed answers, a claim found in a meeting, a written brief or report.
- A spoken question through a microphone, and a WhatsApp message on a real phone.
- The real Brain, with its own sign-in, tasks and TAI.
