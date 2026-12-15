# M2, Data Lens and tasks in Brain: acceptance by hand

The shortfall needs three loads, so it takes three days on a real schedule: half an hour on the first, ten minutes on each
of the others. On a local stack an hour is enough (see "In one sitting").

| Person (local stack) | Role |
|---|---|
| Rania Aziz | CFO |
| Omar Siddiqui | Finance manager, activates loads |
| Hana Qureshi | Receivables, at the Development business; owns the receivables figures |
| Layla Khoury, Yousef Saleh, Nadia Rahman | Project lead, team member, data administrator: no Data Lens |

## Day 1: a lens, a load, a finding, a task (M2.1, M2.2)

1. Before the load, as Rania: **Data Lens**, **Lenses**, **New lens**. Name: "Overdue stays small". Objective: "No project has
   more than a little overdue". KPI: Receivables overdue. Value: 1. Leave "The KPI's owner" ticked. **Create**.
2. The load arrives. On a local stack, Omar makes it active: **Admin**, **Loads**, "Month-end, October 2026", **Controls and
   activate**, a reason, **Activate**.
3. Wait two minutes. As Rania, open **Data Lens**. Expect: a finding for each project over the line of your new lens, and
   **Collections against plan, Treppan Tower**.
4. Open that finding and choose **Raise task**. The target is already filled in. Owner: Hana. **Create in Brain**.
5. As Hana, open Data Lens: the new lens's findings are there for her too.

## Day 2: marked done (M2.1, M2.2)

1. The next load arrives ("10 November 2026" on a local stack).
2. As Hana, read your notifications in Brain. Expect: the findings a second load agrees with, the new lens's among them.
3. As Hana, mark the task done in Brain.
4. Within two minutes **Evidence**, **Tracked tasks** shows it as "Awaiting evidence". The collections figure has not reached its target.

## Day 3: verified (M2.1)

1. The third load arrives ("17 November 2026"). Wait two minutes.
2. **Tracked tasks** shows the task as **Verified**, with the figure when raised, now and the target.

## M2.3 A department sees only its own

As Hana, open Receivables and collections, then the figure Receivables overdue. The breakdown has one business: Development.
Compare Data Lens as Hana and as Rania: Rania has more findings. Hana has none about another business.

## M2.4 No figure in a task, a notification or WhatsApp

Open the task in Brain, then every notification the three days produced, in the app, by email and by WhatsApp. Expect names and
directions ("below the objective"), and no amount, percentage or count. WhatsApp needs a real number: it cannot be checked on a local stack.

## M2.5 At most five data items a day

Count what Hana and Rania were told on each day: never more than five, though Data Lens holds more.

## M2.6 Who must not see it

As Layla, Yousef and Nadia there is no Data Lens in the sidebar. `/data/lens` in the address bar shows no finding.

## In one sitting

The engine tells people with the first load of a working day. On one afternoon, therefore, the second day's notifications
wait until tomorrow; everything else can be seen at once. A load older than one already followed changes nothing: the walk needs a
stack on which no later load was active. The automatic run prepares one, and moves the clock a day between loads:

    cd web && npx playwright test m2

## Result

The last automatic run, on the sample ledger: `docs/acceptance/RESULTS.md`.

| Point | Result | Date, name |
|---|---|---|
| M2.1 finding, task, done, verified | | |
| M2.2 a lens made in the app | | |
| M2.3 a department's rows only | | |
| M2.4 no figure leaves | | |
| M2.5 five a day | | |
| M2.6 refusals | | |
