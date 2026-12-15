# Demonstration walkthrough

For the meeting with Venkat and Yousuf. About 23 minutes. Figures below are from the sample ledger as of the 17 November load. Say "sample data" once at the start; the label stays on screen throughout.

## Before the meeting

1. Start the API, the worker and the front end (README, "Run it without Docker").
2. Put a model key in `.env` and restart the API and worker. Sections 8 and 10 need it; everything else works without one. Check by asking one question and building one dashboard beforehand.
3. Open the application as the CFO (profile menu, bottom left). Make sure the 17 November load is current (Data and meaning → Loads).
4. The dev database already holds demo records made through the application:
   - two tasks, both raised on the 31 October load;
   - eight pins on two pages, "My dashboard" and "Board pack";
   - one room, "Receivables under review: disputed invoices".

   Keep them. `scripts/reset_workspace.py --yes` deletes them, along with everything else people have made.

## 1. The group on one page (2 min)

**Finance → Group overview.**

- Six figures: cash AED 469.3M, free cash AED 274.6M, net cash movement, receivables overdue AED 30.3M, payables due in 30 days AED 32.4M, net result. Each compares itself with the previous load or the previous period.
- "8 of 8 checks passed": this load reconciles to the source system's own totals.
- Receivables overdue says **Under review**. Point at it and leave it for section 5.
- Cash exposure by project is marked **Proposed definition**. Say that the CFO's team decides what it means.

What to say: the figures were built once from definitions, and they are the same for everyone, within what each person may see.

## 2. Where a figure comes from (3 min)

This is the question from the earlier meeting, "this figure is coming from where?"

1. Click **Receivables overdue**. The Source panel opens with the definition, the formula, the owner, what it reconciles to, and the as-of date.
2. **Break down by** is set to business. Click **Development**, then **Lake Central**. The breadcrumb shows the trail; remove a step to go back.
3. Scroll to **Transactions**: the invoices, with due dates and days overdue. **Download CSV**.
4. Open **How it was calculated** to show the SQL. Nothing is typed into a spreadsheet along the way.

## 3. Slice it, then drill into it (3 min)

**Profit and loss.**

1. Open **Period**. Besides the presets there are years, quarters and months. Choose **Q4 2026**. The header reads "Q4 2026 to date", and every figure follows it, the twelve-month trends included. Only the thirteen-week projection on Cash flow keeps its own window.
2. **Net result by business**: Hospitality is the only business below zero, AED −2.4M. Click its bar. The menu offers **Drill down to legal entity**, **Break down by…**, **Show only Hospitality on this page**, and **See the transactions**.
3. **Break down by… → Statement line**. The chart redraws in place: revenue AED 2.5M, cost of sales AED −0.4M, operating cost AED −4.5M. The breadcrumb above it reads "Net result by business › Hospitality".
4. Click **Operating cost** and **Break down by… → Account**. Refurbishment and maintenance is AED −3.1M of it. **Up one level** steps back; the breadcrumb returns to the top.

Then **Cash flow**:

- With **Period → October 2026**, receipts are AED 66.2M against AED 35.8M in September (+85.1%). With **Year to date** and **Compare with → Same period last year**, AED 484.3M against AED 425.9M for 1 January to 17 November 2025 (+13.7%).
- On **Receipts and payments by month**, switch **Month** to **Quarter**. The title follows.

Then **Receivables and collections**: the filter bar offers this view's own filters, each saying how many figures it narrows. Customer segment, for example, narrows 7 of 11. Choose **Ageing → Over 90 days**. The collections tiles say "Not filtered by ageing", because instalments have no ageing.

Finally open **VAT**. A project chosen on another view shows as "not used on this view": VAT is held by legal entity, so a project filter would have emptied it.

What to say: every view offers the filters that fit it; the time picker covers presets, years, quarters and months; and any chart can be opened one level at a time without losing the page.

## 4. Cash flow and the next thirteen weeks (2 min)

**Cash flow.**

- The waterfall runs from opening cash on 1 January to closing cash on 17 November, by category: collections, funding, contractor payments, payroll.
- Click a bar to see its lines.
- **Next thirteen weeks** is labelled a projection from open items: instalments not yet collected and vendor invoices not yet paid. It is not a forecast; say so.

## 5. Collections, and why October fell behind (3 min)

**Receivables and collections.**

1. The ageing by project, and collections against plan by month.
2. Filter **Project → Treppan Tower**. Click the October point on "Collected against instalments due" and choose **See the transactions**.
3. In Source, break down by **Invoicing**. Instalments invoiced on time are 97.5% collected; those invoiced late are 80.9%.

Say: the October milestone invoices went out late. That is the cause, and it came from the data, not from a person's explanation.

## 6. Tasks that close only when the figure moves (3 min)

**Tasks.**

- **Bring Treppan Tower collections back to plan**: raised on the 31 October load at 57.1%, target 90%, now 91.7%. It sits in **Figure moved**: the figure has reached the target, but the owner (the Collections Lead) has not yet said the work is done.
- **Reconcile the Hospitality operating account**: the owner marked it done, but unreconciled lines went from 16 to 41. It stays **Done, awaiting figure**. Nobody can close it by hand.

Show the loop happening:
1. Go to Data and meaning → Loads and make **31 October** current. The overview's figures go back.
2. Open the Treppan Tower task: the history shows 57.1% → 82.5% → 91.7% across the three loads.
3. Make **17 November** current again.

## 7. A room on one KPI (2 min)

**Rooms → Receivables under review: disputed invoices.**

- Left: the shared chart, which everyone in the room sees.
- Middle: the thread. A comment, a piece of evidence with pin 1, and a decision. A decision cannot be recorded until the room holds evidence: no statement without a figure.
- Right: each person's private side panel. Questions there stay private until **Move to room**.

Then **Close and controls**: Watch has flagged the new status "Disputed" and a new column in the payables extract. That is why receivables are under review. **Mark as explained** clears it.

## 8. A dashboard from a prompt (3 min, needs the model)

1. From **Receivables and collections**, click **New dashboard from this view**.
2. Type: "Receivables for the Development business by project, show what is over 90 days, and add collections against plan by month".
3. The dashboard is built from the catalogue. Anything it could not build is listed under **Left out of this dashboard**, with an offer to ask it instead. The filter bar offers the filters that suit its figures, and the same period picker and drill-down as the standard views.
4. Revise: "make ageing a table". Revisions are kept.
5. **Save as template**. **Download PDF** or **Excel**.

Say: the model chose the measures and the layout; every figure on the page is still produced from its definition, with the same Source and drill as the standard views.

## 9. My dashboard and alerts (1 min)

**My dashboard.** Two pages, "My dashboard" and "Board pack". The receivables overdue pin has an alert that has fired (a change of more than 3% since the last load). The bell at the top shows the same alert.

## 10. Ask (2 min, needs the model)

Ask, in order:

1. "Which project should I worry about on cash?" A composed answer: cash exposure by project.
2. "Where am I losing money this quarter?" Hospitality, AED −2.4M, the only business at a loss in Q4 (a refurbishment closed part of the property).
3. "Which VAT returns are blocked and why?" Fakhruddin Contracting, 2026-Q2, AED 475,536. Reason: a tax authority query on input VAT evidence.
4. "Show receivables over 60 days by unit for Treppan Tower". An exploratory answer, labelled not certified, with its SQL.

Every answer carries its label: Certified, Composed or Exploratory.

## 11. The right people see the right figures (1 min)

Switch to **Head of hospitality** in the profile menu. Only Hospitality is visible: filters, figures, drill, exports. Switch to **Project finance lead – Treppan Tower**. Only that project is visible, and VAT is empty because VAT is not held by project. Switch back to the CFO.

Say: access is enforced in the database, not in the screen.

## Questions you may get

- **Is this their data?** No. It is generated, and every screen and export says "Sample data". The real extracts load through the same file contract.
- **Why should they trust a number?** Definitions are written down, every load is reconciled to the source system's own totals, and every figure opens to its transactions and SQL. Where a check fails, the figures say "Under review".
- **Does the model see the figures?** Only the rows behind an answer. It never writes a figure: the backend puts the numbers into the text. With real data the model is the local one, through the Brain's gateway.
- **What is not built?** The ERP connection, sign-on, the TAI task registry, scheduled loads and alerts in Teams or mail. See README, "Not in this prototype".
