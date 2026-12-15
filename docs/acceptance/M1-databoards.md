# M1, Databoards: acceptance by hand

About 30 minutes. One person follows the steps, one ticks the last column. The points are the execution plan's.

**Before you start.** Open the address your administrator gave you (on a local stack `http://localhost:5195/data/`). On a local
stack you choose a seeded person at sign-in; on Brain you sign in as yourself, and the people below are whoever holds
that role. While the figures come from the generated ledger, every finance page says "Sample data".

| Person (local stack) | Role |
|---|---|
| Rania Aziz | CFO |
| Hana Qureshi | Receivables, at the Development business |
| Karim Haddad | Head of Development & Delivery |
| Yousef Saleh | Team member, no finance access |
| Nadia Rahman | Data administrator |

## M1.1 Sign in once, drill to a transaction

1. Sign in as Hana. Choose **Finance views** in the sidebar, then **Receivables and collections**.
2. Choose the figure **Receivables overdue**. A panel opens from the side.
3. Under Break down by, choose **Development**, then **Treppan Tower**.
4. Read the list under Transactions.

Expect: invoices, each with its number, customer, unit and due date, all at Treppan Tower. You were never asked to sign in again.
Do the same as Rania from **Cash flow**: any figure opens to its bank or ledger lines.

## M1.2 The figures match, and each shows its load

1. As Rania, open Receivables and collections. Beside the heading: "As of" and a date.
2. Open **Receivables overdue**. Beside the figure: "Load:" and the load's name.
3. Choose **checks passed** at the top of the page. Every control total should be marked as passed.
4. **With real data only:** print the ERP's ageing report for the same date and compare the total, then two companies.
   Do the same for cash, against the bank position report.

Step 4 is the acceptance point. It cannot be done on the sample ledger.

## M1.3 A board from a template, exported

1. As Rania: **Databoards**, **Templates**, **Use the template** on Development.
2. **Export**, choose PDF, **Export**. Again with Excel.

Expect: both files open and hold the same figures as the board.

## M1.4 A board published to a department is seen only there

1. As Rania: **Databoards**, **New board**. Type "Cash and receivables overdue" and choose **Build the board**.
2. **Share**, To: "Department: Development & Delivery", **Publish**. Copy the address of the published copy.
3. Sign in as Karim. The board is in his list and opens.
4. Sign in as Hana, then as the CEO. The board is in neither list. Paste its address: it does not open.

Karim sees the board and its titles. A figure his access does not cover stays locked on it.

## M1.5 The sample label

Open Finance views, a single view, Reports and the Brief. Each is headed "Sample data" and a date. Once the ERP extract is
loaded the label must be gone.

## M1.6 Filters, the menu on a figure, evidence

1. On the board from M1.3, change **Period** to Last quarter. The figures change.
2. Open the three dots on a tile. It offers: add to a dashboard, alert, lens, ask, Dataroom, task, export.
3. Choose **Evidence**. It shows the definition, the load and the source lines.

## M1.7 Who must not see it

1. As Yousef, open Finance views: every figure reads "Outside your data access". No amount is shown anywhere.
2. As Nadia, there is no Databoards in the sidebar. Type `/data/boards` in the address bar: it does not open.

## Result

The last automatic run, on the sample ledger: `docs/acceptance/RESULTS.md`.

| Point | Result | Date, name |
|---|---|---|
| M1.1 | | |
| M1.2 | | |
| M1.3 | | |
| M1.4 | | |
| M1.5 | | |
| M1.6 | | |
| M1.7 | | |
