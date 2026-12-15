"""Independent recomputation of the finance KPIs from one load folder's CSV files.

Used only for verification, never for runtime answers. It reads the files with csv and does
the arithmetic with Decimal. It shares no code with the compiler or the SQL views: the view
logic in migrations/finance.sql and the measures in context/registry.yaml are restated here
by hand, so a mistake in either shows up as a difference.
"""

import csv
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, localcontext
from pathlib import Path

import yaml

ZERO = Decimal(0)
TENTH = Decimal("0.1")
FILES = ("entities", "projects", "units", "customers", "vendors", "accounts", "bank_accounts",
         "people", "gl_entries", "sale_contracts", "installments", "ar_invoices", "ar_receipts",
         "ap_invoices", "ap_payments", "bank_transactions", "project_budgets", "vat_returns",
         "period_close", "control_totals")

# The dimension a request names, and the view column that carries it, as in the registry.
DIMENSION_COLUMNS = {"entity": "entity_name", "project": "project_name",
                     "bank_account": "account_label"}
TIME_DIMENSIONS = {"month", "quarter", "due_month", "due_week", "tax_period"}
DATE_COLUMNS = {"v_cash_movements": "txn_date", "v_cash_monthly": "month",
                "v_receivables": "invoice_date", "v_collections": "due_date",
                "v_payables": "invoice_date", "v_gl": "posting_date",
                "v_sales": "contract_date", "v_vat": "period_start", "v_period_close": "month"}


def _sum(column, where=None):
    return ("sum", column, where)


# measure id -> (view, kind, aggregate, row condition, date column override)
MEASURES = {
    "CASH_RECEIPTS": ("v_cash_movements", "flow", _sum("receipt_aed"), None, None),
    "CASH_PAYMENTS": ("v_cash_movements", "flow", _sum("payment_aed"), None, None),
    "NET_CASH_MOVEMENT": ("v_cash_movements", "flow", _sum("amount_aed"), None, None),
    "CASH_BALANCE": ("v_bank_position", "balance", _sum("balance_aed"), None, None),
    "FREE_CASH": ("v_bank_position", "balance", _sum("free_cash_aed"), None, None),
    "RESTRICTED_CASH": ("v_bank_position", "balance", _sum("restricted_cash_aed"), None, None),
    "CASH_CLOSING": ("v_cash_monthly", "series", _sum("closing_balance_aed"), None, None),
    "FREE_CASH_CLOSING": ("v_cash_monthly", "series",
                          _sum("closing_balance_aed", lambda r: r["account_type"] == "Operating"),
                          None, None),
    "RESTRICTED_CASH_CLOSING": ("v_cash_monthly", "series",
                                _sum("closing_balance_aed",
                                     lambda r: r["account_type"] != "Operating"), None, None),
    "UNRECONCILED_LINES": ("v_bank_unreconciled", "balance", ("count",), None, None),
    "UNRECONCILED_AMOUNT": ("v_bank_unreconciled", "balance", _sum("abs_amount_aed"), None,
                            None),
    "AR_OPEN": ("v_receivables", "balance", _sum("open_aed"), None, None),
    "AR_OVERDUE": ("v_receivables", "balance", _sum("overdue_aed"), None, None),
    "AR_OVERDUE_90": ("v_receivables", "balance",
                      _sum("open_aed", lambda r: r["days_overdue"] > 90), None, None),
    "DSO": ("v_receivables", "balance", ("ratio", "open_aed", "invoiced_90d_aed", 90), None,
            None),
    "COLLECTIONS_PLAN": ("v_collections", "flow", _sum("due_aed"),
                         lambda r: r["plan_state"] == "Due", None),
    "COLLECTIONS_ACTUAL": ("v_collections", "flow", _sum("collected_aed"),
                           lambda r: r["plan_state"] == "Due", None),
    "COLLECTIONS_VS_PLAN": ("v_collections", "flow",
                            ("ratio", "collected_aed", "due_aed", 100),
                            lambda r: r["plan_state"] == "Due", None),
    "COLLECTIONS_SHORTFALL": ("v_collections", "flow", _sum("shortfall_aed"),
                              lambda r: r["plan_state"] == "Due", None),
    "AP_OPEN": ("v_payables", "balance", _sum("open_aed"), None, None),
    "AP_OVERDUE": ("v_payables", "balance", _sum("overdue_aed"), None, None),
    "AP_DUE_30": ("v_payables", "balance", _sum("due_30d_aed"), None, None),
    "DPO": ("v_payables", "balance", ("ratio", "open_aed", "purchases_90d_aed", 90), None, None),
    "REVENUE": ("v_gl", "flow", _sum("revenue_aed"), None, None),
    "COST_OF_SALES": ("v_gl", "flow", _sum("cost_of_sales_aed"), None, None),
    "GROSS_MARGIN": ("v_gl", "flow", ("difference", "revenue_aed", "cost_of_sales_aed"), None,
                     None),
    "GROSS_MARGIN_PCT": ("v_gl", "flow", ("margin_pct", "revenue_aed", "cost_of_sales_aed"),
                         None, None),
    "OPERATING_COST": ("v_gl", "flow", _sum("operating_cost_aed"), None, None),
    "NET_RESULT": ("v_gl", "flow", _sum("result_aed"), None, None),
    "SALES_VALUE": ("v_sales", "flow", _sum("contract_value_aed"), None, None),
    "UNITS_SOLD": ("v_sales", "flow", ("count",), None, None),
    "PROJECT_BUDGET": ("v_project_cost", "balance", _sum("budget_aed"), None, None),
    "PROJECT_ACTUAL_COST": ("v_project_cost", "balance", _sum("actual_aed"), None, None),
    "COST_TO_COMPLETE": ("v_project_cost", "balance", _sum("cost_to_complete_aed"), None, None),
    "BUDGET_USED_PCT": ("v_project_cost", "balance", ("ratio", "actual_aed", "budget_aed", 100),
                        None, None),
    "CASH_EXPOSURE": ("v_project_exposure", "balance", _sum("exposure_aed"), None, None),
    "ESCROW_BALANCE": ("v_project_exposure", "balance", _sum("escrow_aed"), None, None),
    "UNCOLLECTED_INSTALMENTS": ("v_project_exposure", "balance", _sum("uncollected_aed"), None,
                                None),
    "OUTPUT_VAT": ("v_vat", "flow", _sum("output_vat_aed"), None, None),
    "INPUT_VAT": ("v_vat", "flow", _sum("input_vat_aed"), None, None),
    "NET_VAT": ("v_vat", "flow", _sum("net_vat_aed"), None, None),
    "VAT_VARIANCE": ("v_vat", "flow", _sum("variance_aed"), None, None),
    "VAT_BLOCKED": ("v_vat", "balance", _sum("blocked_aed"), None, None),
    "VAT_REFUND_PENDING": ("v_vat", "balance", _sum("refund_pending_aed"), None, None),
    "OPEN_PERIODS": ("v_period_close", "balance", _sum("open_periods"), None, None),
    "SCHEDULED_RECEIPTS": ("v_collections", "projection", _sum("shortfall_aed"), None,
                           "due_date"),
    "SCHEDULED_PAYMENTS": ("v_payables", "projection", _sum("open_aed"), None, "due_date"),
}
# Cash balances with a month-end history: for a period that ends on a month end before the
# load date they are the balance at that month end, restated here from the bank lines.
AS_AT = {"CASH_BALANCE", "FREE_CASH", "RESTRICTED_CASH"}
# Every catalogue measure is covered. Ratios are compared at one decimal, as ROUND(..., 1).
RATIOS = {"DSO", "DPO", "COLLECTIONS_VS_PLAN", "GROSS_MARGIN_PCT", "BUDGET_USED_PCT"}
NOT_COVERED = {}


def read_csv(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        return [{k: (v if v != "" else None) for k, v in row.items()}
                for row in csv.DictReader(stream)]


def money(value):
    return Decimal(value) if value is not None else None


def day(value):
    return date.fromisoformat(value) if value else None


def first_of_month(value):
    return date(value.year, value.month, 1)


def last_of_month(value):
    following = date(value.year + (value.month == 12), value.month % 12 + 1, 1)
    return following - timedelta(days=1)


def quarter_label(value):
    return f"{value.year}-Q{(value.month - 1) // 3 + 1}"


def quarter_start(value):
    return date(value.year, (value.month - 1) // 3 * 3 + 1, 1)


def week_start(value):
    return value - timedelta(days=value.weekday())


def add_months(value, months):
    index = value.year * 12 + value.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def period_dates(period, as_of):
    """A named period relative to the as-of date, restated from the design. A calendar year,
    quarter or month (2026, 2026-Q3, 2026-10) that has started ends on the as-of date."""
    if period in (None, "", "all"):
        return None, None
    text = str(period)
    if text[:4].isdigit() and (len(text) == 4 or text[4] == "-"):
        year = int(text[:4])
        if len(text) == 4:
            start, end = date(year, 1, 1), date(year, 12, 31)
        elif text[5] == "Q":
            start = date(year, 3 * int(text[6]) - 2, 1)
            end = add_months(start, 3) - timedelta(days=1)
        else:
            start = date(year, int(text[5:7]), 1)
            end = add_months(start, 1) - timedelta(days=1)
        return start, (min(end, as_of) if start <= as_of else end)
    first = first_of_month(as_of)
    quarter = quarter_start(as_of)
    return {
        "this_month": (first, as_of),
        "last_month": (add_months(first, -1), first - timedelta(days=1)),
        "this_quarter": (quarter, as_of),
        "last_quarter": (add_months(quarter, -3), quarter - timedelta(days=1)),
        "year_to_date": (date(as_of.year, 1, 1), as_of),
        "last_12_months": (add_months(first, -11), as_of),
        "next_13_weeks": (as_of, as_of + timedelta(days=91)),
    }[period]


def ageing(as_of, due):
    if due >= as_of:
        return "Not due"
    late = (as_of - due).days
    return ("1-30 days" if late <= 30 else "31-60 days" if late <= 60
            else "61-90 days" if late <= 90 else "Over 90 days")


def plain(value):
    """A value as the API returns it: dates as ISO text, everything else unchanged."""
    return value.isoformat() if isinstance(value, date) else value


class FinanceOracle:
    def __init__(self, folder):
        self.folder = Path(folder)
        meta = yaml.safe_load((self.folder / "load.yaml").read_text())
        self.as_of = date.fromisoformat(str(meta["as_of"]))
        self.label = meta.get("label")
        self.t = {name: read_csv(self.folder / f"{name}.csv") for name in FILES}
        self.entities = {r["entity_code"]: r for r in self.t["entities"]}
        self.projects = {r["project_code"]: r for r in self.t["projects"]}
        self.units = {r["unit_code"]: r for r in self.t["units"]}
        self.customers = {r["customer_code"]: r for r in self.t["customers"]}
        self.vendors = {r["vendor_code"]: r for r in self.t["vendors"]}
        self.accounts = {r["account_code"]: r for r in self.t["accounts"]}
        self.banks = {r["bank_account_code"]: r for r in self.t["bank_accounts"]}
        self._views = {}

    # -- people and access ---------------------------------------------------------
    def people(self):
        return {r["person_code"]: r for r in self.t["people"]}

    def scope_of(self, person_code):
        """(allowed businesses, allowed projects) for a person; None means all."""
        row = self.people()[person_code]
        split = lambda v: None if v == "*" else v.split("|")  # noqa: E731
        return {"businesses": split(row["businesses"]), "projects": split(row["projects"])}

    # -- the views, unscoped ------------------------------------------------------------
    def entity_columns(self, code):
        entity = self.entities[code]
        return {"business": entity["business"], "entity": code,
                "entity_name": entity["entity_name"], "_entity": code}

    def project_name(self, code):
        return self.projects[code]["project_name"] if code in self.projects else None

    def view(self, name):
        if name not in self._views:
            self._views[name] = getattr(self, "_" + name)()
        return self._views[name]

    def _v_cash_movements(self):
        rows = []
        for t in self.t["bank_transactions"]:
            bank = self.banks[t["bank_account_code"]]
            amount, when = money(t["amount_aed"]), day(t["txn_date"])
            rows.append(dict(
                self.entity_columns(t["entity_code"]), _project=t["project_code"],
                txn_id=t["txn_id"], txn_date=when, month=first_of_month(when),
                quarter=quarter_label(when), bank_account=t["bank_account_code"],
                bank_name=bank["bank_name"], account_label=bank["account_label"],
                account_type=bank["account_type"], project=t["project_code"],
                project_name=self.project_name(t["project_code"]),
                cash_flow_category=t["cash_flow_category"],
                direction="Receipt" if amount >= 0 else "Payment",
                counterparty_type=t["counterparty_type"],
                counterparty=t["counterparty_name"] or "Not recorded",
                description=t["description"], amount_aed=amount,
                receipt_aed=max(amount, ZERO), payment_aed=max(-amount, ZERO),
                matched_doc_no=t["matched_doc_no"], reconciled_date=day(t["reconciled_date"])))
        return rows

    def ledger_by_account(self):
        totals = defaultdict(Decimal)
        for g in self.t["gl_entries"]:
            totals[g["account_code"]] += money(g["debit_aed"]) - money(g["credit_aed"])
        return totals

    def _v_bank_position(self):
        lines = defaultdict(list)
        for t in self.t["bank_transactions"]:
            lines[t["bank_account_code"]].append(t)
        ledger = self.ledger_by_account()
        rows = []
        for code, b in self.banks.items():
            own = lines[code]
            balance = money(b["opening_balance_aed"]) + sum(
                (money(t["amount_aed"]) for t in own), ZERO)
            open_lines = [t for t in own if not t["reconciled_date"]]
            reconciled = [day(t["reconciled_date"]) for t in own if t["reconciled_date"]]
            last = max(reconciled) if reconciled else None
            operating = b["account_type"] == "Operating"
            rows.append(dict(
                self.entity_columns(b["entity_code"]), _project=b["project_code"],
                bank_account=code, bank_name=b["bank_name"], account_label=b["account_label"],
                account_type=b["account_type"], project=b["project_code"],
                project_name=self.project_name(b["project_code"]), currency=b["currency"],
                balance_aed=balance, free_cash_aed=balance if operating else ZERO,
                restricted_cash_aed=ZERO if operating else balance,
                ledger_balance_aed=ledger.get(b["gl_account_code"], ZERO),
                statement_less_ledger_aed=balance - ledger.get(b["gl_account_code"], ZERO),
                unmatched_aed=sum((money(t["amount_aed"]) for t in own
                                   if not t["matched_doc_no"]), ZERO),
                unreconciled_lines=len(open_lines),
                unreconciled_aed=sum((abs(money(t["amount_aed"])) for t in open_lines), ZERO),
                last_txn_date=max((day(t["txn_date"]) for t in own), default=None),
                last_reconciled_date=last,
                days_since_reconciled=(self.as_of - last).days if last else None))
        return rows

    def _v_cash_monthly(self):
        net = defaultdict(Decimal)
        for t in self.t["bank_transactions"]:
            net[(t["bank_account_code"], first_of_month(day(t["txn_date"])))] += money(
                t["amount_aed"])
        rows = []
        for code, b in self.banks.items():
            month, closing = first_of_month(day(b["opening_date"])), money(
                b["opening_balance_aed"])
            while month <= first_of_month(self.as_of):
                closing += net[(code, month)]
                rows.append(dict(
                    self.entity_columns(b["entity_code"]), _project=b["project_code"],
                    month=month, quarter=quarter_label(month), bank_account=code,
                    bank_name=b["bank_name"], account_label=b["account_label"],
                    account_type=b["account_type"], project=b["project_code"],
                    project_name=self.project_name(b["project_code"]),
                    net_movement_aed=net[(code, month)], closing_balance_aed=closing))
                month = add_months(month, 1)
        return rows

    def _v_bank_unreconciled(self):
        rows = []
        for r in self.view("v_cash_movements"):
            if r["reconciled_date"] is not None:
                continue
            age = (self.as_of - r["txn_date"]).days
            rows.append(dict(
                {k: r[k] for k in ("business", "entity", "entity_name", "_entity", "_project",
                                   "txn_id", "txn_date", "bank_account", "bank_name",
                                   "account_label", "account_type", "project", "project_name",
                                   "description", "counterparty", "amount_aed")},
                abs_amount_aed=abs(r["amount_aed"]),
                reconciliation_state="No ledger document" if r["matched_doc_no"] is None
                else "Matched, not signed off",
                days_outstanding=age,
                age_bucket="0-7 days" if age <= 7 else "8-14 days" if age <= 14
                else "15-30 days" if age <= 30 else "Over 30 days"))
        return rows

    def received_by_invoice(self, table, column="invoice_no"):
        totals = defaultdict(Decimal)
        last = {}
        for r in self.t[table]:
            totals[r[column]] += money(r["amount_aed"])
            when = day(r.get("receipt_date") or r.get("payment_date"))
            last[r[column]] = max(last.get(r[column], when), when)
        return totals, last

    def _v_receivables(self):
        received, last = self.received_by_invoice("ar_receipts")
        rows, as_of = [], self.as_of
        for i in self.t["ar_invoices"]:
            total, got = money(i["total_aed"]), received.get(i["invoice_no"], ZERO)
            invoiced, due = day(i["invoice_date"]), day(i["due_date"])
            customer = self.customers[i["customer_code"]]
            unit = self.units.get(i["unit_code"]) if i["unit_code"] else None
            rows.append(dict(
                self.entity_columns(i["entity_code"]), _project=i["project_code"],
                invoice_no=i["invoice_no"], invoice_date=invoiced, due_date=due,
                month=first_of_month(invoiced), quarter=quarter_label(invoiced),
                due_month=first_of_month(due), project=i["project_code"],
                project_name=self.project_name(i["project_code"]), unit=i["unit_code"],
                unit_type=unit["unit_type"] if unit else None,
                customer_code=i["customer_code"], customer=customer["customer_name"],
                customer_segment=customer["segment"], revenue_type=i["revenue_type"],
                invoice_status=i["status"], invoice_aed=total, received_aed=got,
                open_aed=total - got, overdue_aed=total - got if due < as_of else ZERO,
                invoiced_90d_aed=total if invoiced > as_of - timedelta(days=90) else ZERO,
                days_overdue=max((as_of - due).days, 0), ageing_bucket=ageing(as_of, due),
                last_receipt_date=last.get(i["invoice_no"])))
        return rows

    def instalment_billing(self):
        """Per instalment: first invoice, its date, and every receipt on any of its invoices."""
        by_invoice, _ = self.received_by_invoice("ar_receipts")
        billed, received = {}, defaultdict(Decimal)
        for i in self.t["ar_invoices"]:
            key = i["installment_id"]
            if not key:
                continue
            when = day(i["invoice_date"])
            first = billed.get(key)
            billed[key] = (min(first[0], i["invoice_no"]) if first else i["invoice_no"],
                           min(first[1], when) if first else when)
            received[key] += by_invoice.get(i["invoice_no"], ZERO)
        return billed, received

    def _v_collections(self):
        billed, received = self.instalment_billing()
        rows, as_of = [], self.as_of
        for n in self.t["installments"]:
            due, amount = day(n["due_date"]), money(n["amount_aed"])
            invoice = billed.get(n["installment_id"])
            collected = min(received.get(n["installment_id"], ZERO), amount)
            unit = self.units.get(n["unit_code"])
            rows.append(dict(
                self.entity_columns(n["entity_code"]), _project=n["project_code"],
                installment_id=n["installment_id"], contract_no=n["contract_no"], due_date=due,
                month=first_of_month(due), quarter=quarter_label(due), due_week=week_start(due),
                project=n["project_code"], project_name=self.project_name(n["project_code"]),
                unit=n["unit_code"], unit_type=unit["unit_type"] if unit else None,
                customer=self.customers[n["customer_code"]]["customer_name"],
                milestone=n["milestone"], plan_state="Due" if due <= as_of else "Scheduled",
                invoice_no=invoice[0] if invoice else None,
                invoice_date=invoice[1] if invoice else None,
                invoicing_state="Not invoiced" if not invoice
                else "Invoiced late" if invoice[1] > due else "Invoiced on time",
                due_aed=amount, collected_aed=collected, shortfall_aed=amount - collected))
        return rows

    def _v_payables(self):
        paid, _ = self.received_by_invoice("ap_payments")
        rows, as_of = [], self.as_of
        for i in self.t["ap_invoices"]:
            total, out = money(i["total_aed"]), paid.get(i["invoice_no"], ZERO)
            invoiced, due = day(i["invoice_date"]), day(i["due_date"])
            vendor = self.vendors[i["vendor_code"]]
            open_aed = total - out
            rows.append(dict(
                self.entity_columns(i["entity_code"]), _project=i["project_code"],
                invoice_no=i["invoice_no"], invoice_date=invoiced, due_date=due,
                month=first_of_month(invoiced), quarter=quarter_label(invoiced),
                due_week=week_start(due), project=i["project_code"],
                project_name=self.project_name(i["project_code"]),
                vendor_code=i["vendor_code"], vendor=vendor["vendor_name"],
                vendor_category=vendor["category"], cost_category=i["cost_category"],
                invoice_aed=total, paid_aed=out, open_aed=open_aed,
                overdue_aed=open_aed if due < as_of else ZERO,
                due_30d_aed=open_aed if as_of <= due < as_of + timedelta(days=30) else ZERO,
                purchases_90d_aed=total if invoiced > as_of - timedelta(days=90) else ZERO,
                days_overdue=max((as_of - due).days, 0), ageing_bucket=ageing(as_of, due)))
        return rows

    def _v_gl(self):
        rows = []
        for g in self.t["gl_entries"]:
            account = self.accounts.get(g["account_code"])
            if account is None:  # the view joins the chart of accounts
                continue
            debit, credit, posted = money(g["debit_aed"]), money(g["credit_aed"]), day(
                g["posting_date"])
            kind, line = account["account_class"], account["statement_line"]
            rows.append(dict(
                self.entity_columns(g["entity_code"]), _project=g["project_code"],
                entry_id=int(g["entry_id"]), doc_no=g["doc_no"], posting_date=posted,
                month=first_of_month(posted), quarter=quarter_label(posted),
                project=g["project_code"], project_name=self.project_name(g["project_code"]),
                account_code=g["account_code"], account_name=account["account_name"],
                account_class=kind, statement_line=line or "Balance sheet",
                cost_centre=g["cost_centre"], description=g["description"], source=g["source"],
                debit_aed=debit, credit_aed=credit, amount_aed=debit - credit,
                revenue_aed=credit - debit if kind == "Revenue" else ZERO,
                cost_of_sales_aed=debit - credit if line == "Cost of sales" else ZERO,
                operating_cost_aed=debit - credit
                if kind == "Expense" and line is not None and line != "Cost of sales" else ZERO,
                result_aed=credit - debit if kind in ("Revenue", "Expense") else ZERO,
                currency=g["currency"], amount_local=money(g["amount_local"])))
        return rows

    def _v_sales(self):
        rows = []
        for s in self.t["sale_contracts"]:
            signed = day(s["contract_date"])
            unit = self.units[s["unit_code"]]
            rows.append(dict(
                self.entity_columns(s["entity_code"]), _project=s["project_code"],
                contract_no=s["contract_no"], contract_date=signed,
                month=first_of_month(signed), quarter=quarter_label(signed),
                project=s["project_code"], project_name=self.project_name(s["project_code"]),
                unit=s["unit_code"], unit_type=unit["unit_type"],
                customer=self.customers[s["customer_code"]]["customer_name"],
                broker=s["broker"] or "Direct", area_sqft=money(unit["area_sqft"]),
                contract_value_aed=money(s["contract_value_aed"])))
        return rows

    def ap_net_by_project(self, by_category):
        totals = defaultdict(Decimal)
        for i in self.t["ap_invoices"]:
            if i["project_code"]:
                key = (i["project_code"], i["cost_category"]) if by_category else i[
                    "project_code"]
                totals[key] += money(i["net_aed"])
        return totals

    def _v_project_cost(self):
        actual = self.ap_net_by_project(True)
        rows = []
        for b in self.t["project_budgets"]:
            project = self.projects[b["project_code"]]
            budget, brought = money(b["budget_aed"]), money(b["brought_forward_aed"])
            spent = actual.get((b["project_code"], b["cost_category"]), ZERO)
            rows.append(dict(
                self.entity_columns(project["entity_code"]), _project=b["project_code"],
                project=b["project_code"], project_name=project["project_name"],
                project_status=project["status"], cost_category=b["cost_category"],
                budget_aed=budget, committed_aed=money(b["committed_aed"]),
                actual_aed=brought + spent, cost_to_complete_aed=budget - brought - spent))
        return rows

    def _v_project_exposure(self):
        budget, brought = defaultdict(Decimal), defaultdict(Decimal)
        for b in self.t["project_budgets"]:
            budget[b["project_code"]] += money(b["budget_aed"])
            brought[b["project_code"]] += money(b["brought_forward_aed"])
        actual = self.ap_net_by_project(False)
        escrow = defaultdict(Decimal)
        balances = {r["bank_account"]: r["balance_aed"] for r in self.view("v_bank_position")}
        for code, b in self.banks.items():
            if b["account_type"] == "Escrow" and b["project_code"]:
                escrow[b["project_code"]] += balances[code]
        _, received = self.instalment_billing()
        contracted, collected = defaultdict(Decimal), defaultdict(Decimal)
        for n in self.t["installments"]:
            amount = money(n["amount_aed"])
            contracted[n["project_code"]] += amount
            collected[n["project_code"]] += min(received.get(n["installment_id"], ZERO), amount)
        sold = defaultdict(int)
        for s in self.t["sale_contracts"]:
            sold[s["project_code"]] += 1
        rows = []
        for code, p in self.projects.items():
            to_complete = budget[code] - brought[code] - actual.get(code, ZERO)
            uncollected = contracted[code] - collected[code]
            rows.append(dict(
                self.entity_columns(p["entity_code"]), _project=code, project=code,
                project_name=p["project_name"], project_status=p["status"],
                location=p["location"], handover_date=day(p["handover_date"]),
                total_units=int(p["total_units"]), units_sold=sold[code],
                budget_aed=budget[code], actual_cost_aed=brought[code] + actual.get(code, ZERO),
                cost_to_complete_aed=to_complete, escrow_aed=escrow[code],
                uncollected_aed=uncollected,
                exposure_aed=to_complete - escrow[code] - uncollected))
        return rows

    def _v_vat(self):
        ledger = defaultdict(lambda: [ZERO, ZERO])
        for g in self.t["gl_entries"]:
            account = self.accounts.get(g["account_code"])
            if account is None or g["source"] == "VAT settlement":
                continue
            line = account["statement_line"]
            if line not in ("Output VAT", "Input VAT"):
                continue
            slot = ledger[(g["entity_code"], quarter_start(day(g["posting_date"])))]
            debit, credit = money(g["debit_aed"]), money(g["credit_aed"])
            if line == "Output VAT":
                slot[0] += credit - debit
            else:
                slot[1] += debit - credit
        rows = []
        for r in self.t["vat_returns"]:
            start = day(r["period_start"])
            output, inputs = ledger.get((r["entity_code"], start), [ZERO, ZERO])
            filed = money(r["filed_net_vat_aed"])
            status = r["status"]
            rows.append(dict(
                self.entity_columns(r["entity_code"]), _project=None,
                return_id=r["return_id"], tax_period=r["tax_period"], period_start=start,
                period_end=day(r["period_end"]), due_date=day(r["due_date"]),
                return_status=status, filed_date=day(r["filed_date"]),
                paid_date=day(r["paid_date"]), blocked_reason=r["blocked_reason"] or "",
                output_vat_aed=output, input_vat_aed=inputs, net_vat_aed=output - inputs,
                filed_net_vat_aed=filed if filed is not None else ZERO,
                variance_aed=ZERO if filed is None else output - inputs - filed,
                blocked_aed=abs(filed or ZERO) if status == "Blocked" else ZERO,
                blocked_returns=1 if status == "Blocked" else 0,
                refund_pending_aed=abs(filed or ZERO)
                if status in ("Refund claimed", "Blocked") else ZERO))
        return rows

    def _v_period_close(self):
        rows = []
        for c in self.t["period_close"]:
            month = day(c["period_month"])
            is_open = c["status"] == "Open"
            rows.append(dict(
                self.entity_columns(c["entity_code"]), _project=None, month=month,
                close_status=c["status"], closed_date=day(c["closed_date"]),
                open_periods=1 if is_open else 0,
                days_since_period_end=max((self.as_of - last_of_month(month)).days, 0)
                if is_open else 0))
        return rows

    # -- scope ------------------------------------------------------------------------------
    def rows(self, view, scope=None, page=None):
        """A view's rows as a person with this scope sees them under these page filters."""
        scope, page = scope or {}, {k: v for k, v in (page or {}).items() if v}
        businesses, projects = scope.get("businesses"), scope.get("projects")
        result = []
        rows = self.view(view)
        # A view held by legal entity (VAT returns, period close) has no project to narrow by:
        # the page's project filter leaves it whole. Access to projects still applies.
        if rows and "project" not in rows[0]:
            page.pop("project", None)
        for row in rows:
            if businesses is not None and row["business"] not in businesses:
                continue
            if page.get("business") and row["business"] != page["business"]:
                continue
            if page.get("entity") and row["_entity"] != page["entity"]:
                continue
            project = row["_project"]
            if projects is not None and project not in projects:
                continue
            if page.get("project") and project != page["project"]:
                continue
            result.append(row)
        return result

    # -- measures ------------------------------------------------------------------------
    def column_for(self, view, dimension):
        sample = self.view(view)[0]
        preferred = DIMENSION_COLUMNS.get(dimension, dimension)
        if preferred in sample:
            return preferred
        if dimension in sample:
            return dimension
        raise KeyError(f"{view} has no column for {dimension}")

    def period(self, period=None, date_from=None, date_to=None):
        if period:
            return period_dates(period, self.as_of)
        return date_from, date_to

    def value(self, measure_id, filters=None, group_by=None, period=None, date_from=None,
              date_to=None, scope=None, page=None):
        """The figure, or {group key tuple: figure} when grouped."""
        view, kind, aggregate, condition, date_override = MEASURES[measure_id]
        start, end = self.period(period, date_from, date_to)
        start = date.fromisoformat(start) if isinstance(start, str) else start
        end = date.fromisoformat(end) if isinstance(end, str) else end
        date_column = date_override or DATE_COLUMNS.get(view)
        selected = []
        wanted = {self.column_for(view, d): {str(plain(v)) for v in (
            values if isinstance(values, list) else [values])}
            for d, values in (filters or {}).items()}
        monthly = self.view("v_cash_monthly")[0]
        restate = (measure_id in AS_AT and end is not None and end < self.as_of
                   and end == last_of_month(end)
                   and all(DIMENSION_COLUMNS.get(d, d) in monthly or d in monthly
                           for d in [*(group_by or []), *(filters or {})]))
        source = self.bank_position_on(end, scope, page) if restate else self.rows(view, scope,
                                                                                    page)
        for row in source:
            if condition and not condition(row):
                continue
            if kind != "balance" and date_column:
                if start and row[date_column] < start:
                    continue
                if end and row[date_column] > end:
                    continue
            if any(row[c] is None or str(plain(row[c])) not in v for c, v in wanted.items()):
                continue
            selected.append(row)
        if not group_by:
            return self.aggregate(aggregate, selected)
        columns = [self.column_for(view, d) for d in group_by]
        groups = defaultdict(list)
        for row in selected:
            groups[tuple(plain(row[c]) for c in columns)].append(row)
        return {key: self.aggregate(aggregate, rows) for key, rows in groups.items()}

    @staticmethod
    def aggregate(aggregate, rows):
        kind = aggregate[0]
        if kind == "count":
            return len(rows)
        if not rows:
            return None
        total = lambda c: sum((r[c] for r in rows), ZERO)  # noqa: E731
        if kind == "sum":
            _, column, when = aggregate
            return sum(((r[column] if (when is None or when(r)) else ZERO) for r in rows), ZERO)
        if kind == "difference":
            return total(aggregate[1]) - total(aggregate[2])
        with localcontext() as context:
            context.prec = 50
            if kind == "ratio":
                _, top, bottom, factor = aggregate
                if total(bottom) == 0:
                    return None
                return (factor * total(top) / total(bottom)).quantize(TENTH, ROUND_HALF_UP)
            if kind == "margin_pct":
                revenue, cost = total(aggregate[1]), total(aggregate[2])
                if revenue == 0:
                    return None
                return (100 * (revenue - cost) / revenue).quantize(TENTH, ROUND_HALF_UP)
        raise ValueError(kind)

    # -- balances on any date, for bridges ------------------------------------------------
    def bank_position_on(self, when, scope=None, page=None):
        """v_bank_position rows with each balance at the end of a day: the opening balance
        plus the account's lines to that day. An account opened in a later month is left out."""
        moved = defaultdict(Decimal)
        for t in self.t["bank_transactions"]:
            if day(t["txn_date"]) <= when:
                moved[t["bank_account_code"]] += money(t["amount_aed"])
        rows = []
        for row in self.rows("v_bank_position", scope, page):
            bank = self.banks[row["bank_account"]]
            if first_of_month(day(bank["opening_date"])) > first_of_month(when):
                continue
            balance = money(bank["opening_balance_aed"]) + moved[row["bank_account"]]
            operating = bank["account_type"] == "Operating"
            rows.append(dict(row, balance_aed=balance,
                             free_cash_aed=balance if operating else ZERO,
                             restricted_cash_aed=ZERO if operating else balance))
        return rows

    def cash_on(self, when, scope=None, page=None):
        """Bank balance at the end of a day: opening balances plus every line to that day."""
        total = sum((money(self.banks[r["bank_account"]]["opening_balance_aed"])
                     for r in self.rows("v_bank_position", scope, page)), ZERO)
        return total + sum((r["amount_aed"] for r in self.rows("v_cash_movements", scope, page)
                            if r["txn_date"] <= when), ZERO)

    # -- controls ------------------------------------------------------------------------
    def controls(self):
        """The eight reconciliation controls, recomputed from the files."""
        gl = self.t["gl_entries"]
        ledger = self.ledger_by_account()
        files = {r["control_id"]: money(r["expected_aed"]) for r in self.t["control_totals"]}
        ar = sum((money(i["total_aed"]) for i in self.t["ar_invoices"]), ZERO) - sum(
            (money(r["amount_aed"]) for r in self.t["ar_receipts"]), ZERO)
        ap = sum((money(i["total_aed"]) for i in self.t["ap_invoices"]), ZERO) - sum(
            (money(p["amount_aed"]) for p in self.t["ap_payments"]), ZERO)
        statement = sum((money(b["opening_balance_aed"]) for b in self.banks.values()), ZERO) + sum(
            (money(t["amount_aed"]) for t in self.t["bank_transactions"]), ZERO)
        bank_ledger = sum((ledger.get(b["gl_account_code"], ZERO) for b in self.banks.values()),
                          ZERO)
        unmatched = sum((money(t["amount_aed"]) for t in self.t["bank_transactions"]
                         if not t["matched_doc_no"]), ZERO)
        pairs = {
            "trial_balance_balanced": (ZERO, sum((money(g["debit_aed"]) - money(g["credit_aed"])
                                                  for g in gl), ZERO)),
            "trial_balance_to_erp": (files["trial_balance_debits"],
                                     sum((money(g["debit_aed"]) for g in gl), ZERO)),
            "receivables_to_erp": (files["receivables_subledger"], ar),
            "receivables_to_ledger": (ledger.get("1200", ZERO), ar),
            "payables_to_erp": (files["payables_subledger"], ap),
            "payables_to_ledger": (-ledger.get("2100", ZERO), ap),
            "bank_to_statements": (files["bank_statement_closing"], statement),
            "bank_to_ledger": (unmatched, statement - bank_ledger),
        }
        return {cid: {"expected": e, "actual": a, "difference": a - e,
                      "status": "pass" if a == e else "fail"} for cid, (e, a) in pairs.items()}
