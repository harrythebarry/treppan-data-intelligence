"""Seeded sample ledger for the Treppan Finance prototype.

Writes one folder of CSV files per load under data/input/. The files follow the same
contract the real ERP extracts will follow (see app/ingestion.py). Every figure is
generated; names come from context/sample_reference.yaml.

One timeline is simulated to the final date. Each load is that timeline as it would have
been known on the load's as-of date, so figures move between loads.
"""

import argparse
import csv
import random
import shutil
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261117
START = date(2025, 1, 1)
FINAL = date(2026, 11, 17)
LOADS = [
    (date(2026, 10, 31), "Month-end, October 2026"),
    (date(2026, 11, 10), "10 November 2026"),
    (date(2026, 11, 17), "17 November 2026"),
]
GBP = Decimal("4.62")
CENT = Decimal("0.01")

ACCOUNTS = [
    ("1200", "Trade receivables", "Asset", None),
    ("1400", "Input VAT recoverable", "Asset", "Input VAT"),
    ("1500", "Plant and equipment", "Asset", None),
    ("2100", "Trade payables", "Liability", None),
    ("2300", "Output VAT payable", "Liability", "Output VAT"),
    ("2500", "Shareholder funding", "Liability", None),
    ("3000", "Opening equity", "Equity", None),
    ("4000", "Revenue - property sales", "Revenue", "Revenue"),
    ("4100", "Revenue - management fees", "Revenue", "Revenue"),
    ("4200", "Revenue - hospitality", "Revenue", "Revenue"),
    ("4300", "Revenue - facilities services", "Revenue", "Revenue"),
    ("4400", "Revenue - trading", "Revenue", "Revenue"),
    ("4500", "Revenue - construction contracts", "Revenue", "Revenue"),
    ("5000", "Construction cost", "Expense", "Cost of sales"),
    ("5100", "Sales commission", "Expense", "Cost of sales"),
    ("5200", "Direct service cost", "Expense", "Cost of sales"),
    ("5300", "Cost of goods sold", "Expense", "Cost of sales"),
    ("6000", "Payroll", "Expense", "Operating cost"),
    ("6100", "Rent and utilities", "Expense", "Operating cost"),
    ("6200", "Marketing", "Expense", "Operating cost"),
    ("6300", "Professional fees", "Expense", "Operating cost"),
    ("6400", "IT and software", "Expense", "Operating cost"),
    ("6500", "Refurbishment and maintenance", "Expense", "Operating cost"),
    ("6900", "Bank charges", "Expense", "Finance cost"),
]
BUDGET_SPLIT = [
    ("Main contractor", Decimal("0.55"), "5000"),
    ("MEP", Decimal("0.16"), "5000"),
    ("Facade and finishes", Decimal("0.10"), "5000"),
    ("Consultants", Decimal("0.06"), "5000"),
    ("Authority and infrastructure fees", Decimal("0.05"), "5000"),
    ("Marketing", Decimal("0.04"), "6200"),
    ("Sales commission", Decimal("0.04"), "5100"),
]
CONSTRUCTION = {"Main contractor", "MEP", "Facade and finishes", "Consultants",
                "Authority and infrastructure fees"}
UNIT_TYPES = [("Studio", 0.62, 480), ("1 bedroom", 0.85, 780), ("2 bedroom", 1.25, 1250),
              ("3 bedroom", 1.75, 1900)]
SEASON = {1: 1.25, 2: 1.25, 3: 1.2, 4: 1.0, 5: 0.85, 6: 0.7, 7: 0.65, 8: 0.7, 9: 0.9,
          10: 1.1, 11: 1.25, 12: 1.3}


def money(value):
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def month_starts(first, last):
    current = date(first.year, first.month, 1)
    while current <= last:
        yield current
        current = date(current.year + (current.month == 12), current.month % 12 + 1, 1)


def month_end(day):
    following = date(day.year + (day.month == 12), day.month % 12 + 1, 1)
    return following - timedelta(days=1)


def quarter_starts(first, last):
    for start in month_starts(first, last):
        if start.month in (1, 4, 7, 10):
            yield start


class Ledger:
    """Collects documents for the whole timeline; a load is a date-filtered view of it."""

    def __init__(self, scale):
        self.rng = random.Random(SEED)
        self.scale = scale
        ref = yaml.safe_load((ROOT / "context/sample_reference.yaml").read_text())
        self.entities = ref["entities"]
        self.projects = ref["projects"]
        self.people = ref["people"]
        self.currency = {e["code"]: e["currency"] for e in self.entities}
        self.units, self.customers, self.vendors = [], {}, {}
        self.contracts, self.installments = [], []
        self.ar_invoices, self.ar_receipts = [], []
        self.ap_invoices, self.ap_payments = [], []
        self.bank_accounts, self.bank_txns, self.gl = [], [], []
        self.budgets, self.vat_returns, self.cash = [], [], []
        self.counters = defaultdict(int)
        self.entry_id = 0

    # -- helpers ---------------------------------------------------------------
    def number(self, prefix):
        self.counters[prefix] += 1
        return f"{prefix}-{self.counters[prefix]:06d}"

    def customer(self, code, name, segment):
        self.customers.setdefault(code, dict(customer_code=code, customer_name=name,
                                             segment=segment))
        return code

    def vendor(self, code, name, category):
        self.vendors.setdefault(code, dict(vendor_code=code, vendor_name=name,
                                           category=category))
        return code

    def post(self, day, entity, doc, source, lines, project=None, description=""):
        """lines: (account, debit, credit). Must balance."""
        assert sum(d for _, d, _ in lines) == sum(c for _, _, c in lines), (doc, lines)
        rate = GBP if self.currency[entity] == "GBP" else Decimal(1)
        for account, debit, credit in lines:
            if not debit and not credit:
                continue
            self.entry_id += 1
            self.gl.append(dict(
                entry_id=self.entry_id, doc_no=doc, posting_date=day, entity_code=entity,
                account_code=account, project_code=project, cost_centre=entity,
                description=description, source=source, debit_aed=money(debit),
                credit_aed=money(credit), currency=self.currency[entity],
                amount_local=money((debit - credit) / rate)))

    def bank(self, code, bank, label, entity, kind, opening, project=None):
        gl_code = f"10{len(self.bank_accounts) + 1:02d}"
        self.bank_accounts.append(dict(
            bank_account_code=code, bank_name=bank, account_label=label, entity_code=entity,
            project_code=project, account_type=kind, currency=self.currency[entity],
            gl_account_code=gl_code, opening_date=START,
            opening_balance_aed=money(opening)))

    # -- master data -------------------------------------------------------------
    def build_master(self):
        self.bank("OP-FPD-01", "Emirates NBD", "Development operating", "FPD", "Operating", 46_000_000)
        self.bank("OP-FPD-02", "Mashreq", "Development payroll and overheads", "FPD", "Operating", 12_500_000)
        for p in self.projects:
            if p["plan"] == "construction":
                self.bank(f"ESC-{p['code']}", "Emirates Islamic", f"Escrow - {p['name']}", "FPD",
                          "Escrow", p.get("escrow_opening", 0), p["code"])
        self.bank("RET-MMG", "Emirates Islamic", "Retention - Maimoon Gardens", "FPD", "Retention",
                  13_800_000, "MMG")
        self.bank("OP-FPUK-01", "Barclays", "UK operating", "FPUK", "Operating", 6_400_000)
        for entity, bank, opening in [("FCN", "ADCB", 3_000_000), ("FPM", "Mashreq", 4_200_000),
                                      ("FHO", "Dubai Islamic Bank", 5_600_000),
                                      ("FFM", "ADCB", 3_900_000), ("FTR", "Emirates NBD", 4_800_000)]:
            name = next(e["name"] for e in self.entities if e["code"] == entity)
            self.bank(f"OP-{entity}-01", bank, f"{name.replace('Fakhruddin ', '')} operating",
                      entity, "Operating", opening)
        for account in self.bank_accounts:
            self.post(START, account["entity_code"], "OPEN-" + account["bank_account_code"],
                      "Opening", [(account["gl_account_code"], account["opening_balance_aed"], Decimal(0)),
                                  ("3000", Decimal(0), account["opening_balance_aed"])],
                      description="Opening balance")
        for p in self.projects:
            count = max(6, round(p["units"] * self.scale))
            p["unit_count"] = count
            for index in range(count):
                kind, factor, area = self.rng.choices(UNIT_TYPES, weights=[20, 40, 30, 10])[0]
                floor = 1 + index * 30 // count
                price = money(round(p["price"] * factor * (1 + floor * 0.004)
                                    * self.rng.uniform(0.96, 1.05), -3))
                self.units.append(dict(
                    unit_code=f"{p['code']}-{index + 1:04d}", project_code=p["code"],
                    unit_type=kind, floor=floor,
                    area_sqft=money(area * self.rng.uniform(0.92, 1.1)),
                    list_price_aed=price, sold_on=None))

    # -- development: sales, instalments, invoices, receipts -----------------------
    def milestones(self, project):
        plan, handover = project["plan"], project["handover"]
        if plan == "post_handover":
            dates, day = [], month_end(handover + timedelta(days=75))
            for _ in range(8):
                dates.append(day)
                day = month_end(day + timedelta(days=80))
            return [("Post-handover instalment", d, Decimal("0.0375")) for d in dates], None
        first = project["launch"] + timedelta(days=120)
        dates = [date(q.year, q.month, 15) for q in quarter_starts(first, handover - timedelta(days=75))
                 if date(q.year, q.month, 15) >= first]
        share = Decimal("0.40") / len(dates)
        return [(f"Construction milestone {i + 1}", d, share) for i, d in enumerate(dates)], handover

    def build_sales(self):
        rng = self.rng
        brokers = ["Broker network A", "Broker network B", "Broker network C", "Broker network D"]
        for p in self.projects:
            units = [u for u in self.units if u["project_code"] == p["code"]]
            sold = rng.sample(units, round(len(units) * p["sold"]))
            last = min(FINAL, p["handover"])
            span = (last - p["launch"]).days
            stages, handover = self.milestones(p)
            for unit in sold:
                shape = (1.15, 1.0) if p["handover"] > FINAL else (1.25, 1.5)
                signed = p["launch"] + timedelta(days=int(span * rng.betavariate(*shape)))
                unit["sold_on"] = signed
                contract = self.number("SPA")
                customer = self.customer(f"B{unit['unit_code']}", f"Unit buyer {unit['unit_code']}",
                                         "Unit buyer")
                value = money(unit["list_price_aed"] * Decimal(str(rng.uniform(0.95, 1.0))))
                broker = rng.choice(brokers) if rng.random() < 0.55 else None
                self.contracts.append(dict(
                    contract_no=contract, unit_code=unit["unit_code"], project_code=p["code"],
                    entity_code=p["entity"], customer_code=customer, contract_date=signed,
                    broker=broker, contract_value_aed=value))
                plan = [("Booking", signed, Decimal("0.20"))] if p["plan"] != "post_handover" else []
                plan += [(name, due, share) for name, due, share in stages if due >= signed]
                billed = sum(share for _, _, share in plan)
                if handover:
                    plan.append(("Handover", handover, Decimal(1) - billed))
                for name, due, share in plan:
                    if due < START:
                        continue
                    self.installments.append(dict(
                        installment_id=self.number("INS"), contract_no=contract,
                        unit_code=unit["unit_code"], project_code=p["code"],
                        entity_code=p["entity"], customer_code=customer, milestone=name,
                        due_date=due, amount_aed=money(value * share)))
                if broker and signed >= START:
                    vendor = self.vendor("V-" + broker.replace(" ", "-").upper(), broker, "Sales broker")
                    self.payable(p["entity"], vendor, "Sales commission", "5100",
                                 signed + timedelta(days=15), value * Decimal("0.04"),
                                 project=p["code"], terms=30)

    def receipt_date(self, invoice_date, due, profile):
        on_time, late, very_late = profile
        roll = self.rng.random()
        if roll < on_time:
            day = due + timedelta(days=self.rng.randint(-6, 4))
        elif roll < on_time + late:
            day = due + timedelta(days=self.rng.randint(8, 45))
        elif roll < on_time + late + very_late:
            day = due + timedelta(days=self.rng.randint(46, 150))
        else:
            return None
        return max(day, invoice_date + timedelta(days=1))

    def receivable(self, entity, customer, revenue_type, account, invoice_date, due, net, vat_rate,
                   paid_on, project=None, unit=None, installment=None):
        net = money(net)
        vat = money(net * vat_rate)
        number = self.number("SI")
        invoice = dict(invoice_no=number, entity_code=entity, project_code=project, unit_code=unit,
                       customer_code=customer, installment_id=installment,
                       revenue_type=revenue_type, invoice_date=invoice_date, due_date=due,
                       net_aed=net, vat_aed=vat, total_aed=net + vat, paid_on=paid_on,
                       disputed=False)
        self.ar_invoices.append(invoice)
        self.post(invoice_date, entity, number, "Sales invoice",
                  [("1200", net + vat, Decimal(0)), (account, Decimal(0), net),
                   ("2300", Decimal(0), vat)], project, revenue_type)
        if paid_on:
            name = self.customers[customer]["customer_name"]
            self.cash.append(dict(day=paid_on, entity=entity, amount=net + vat, kind="collection",
                                  category="Customer collections", cp_type="Customer",
                                  cp_code=customer, cp_name=name, project=project, invoice=number))
        return invoice

    def build_instalment_billing(self):
        rng = self.rng
        plans = {p["code"]: p for p in self.projects}
        for item in self.installments:
            project = plans[item["project_code"]]
            due = item["due_date"]
            invoice_date = max(due - timedelta(days=10), START)
            profile = (0.80, 0.11, 0.06)
            if project["plan"] == "post_handover":
                profile = (0.62, 0.16, 0.12)
            if item["milestone"] == "Booking":
                invoice_date, profile = due, (0.97, 0.03, 0.0)
            if item["milestone"] == "Handover":
                profile = (0.84, 0.10, 0.03)
            paid_on = self.receipt_date(invoice_date, due, profile)
            # Planted case: the October milestone invoices for Treppan Tower went out late.
            if item["project_code"] == "TRT" and due == date(2026, 10, 15):
                if rng.random() < 0.45:
                    invoice_date = date(2026, 11, 3)
                    roll = rng.random()
                    paid_on = (date(2026, 11, rng.randint(4, 10)) if roll < 0.55 else
                               date(2026, 11, rng.randint(11, 17)) if roll < 0.87 else None)
                else:
                    paid_on = (date(2026, 10, rng.randint(9, 20)) if rng.random() < 0.95 else None)
            if invoice_date > FINAL:
                continue
            self.receivable(item["entity_code"], item["customer_code"], "Property sale", "4000",
                            invoice_date, due, item["amount_aed"], Decimal(0), paid_on,
                            item["project_code"], item["unit_code"], item["installment_id"])

    # -- payables ------------------------------------------------------------------
    def payable(self, entity, vendor, category, account, invoice_date, net, project=None,
                terms=30, vat_rate=Decimal("0.05"), pay_profile=(0.88, 0.08)):
        if invoice_date > FINAL or invoice_date < START:
            return
        net = money(net)
        vat = Decimal(0) if entity == "FPUK" else money(net * vat_rate)
        number = self.number("PI")
        due = invoice_date + timedelta(days=terms)
        roll = self.rng.random()
        paid_on = (due + timedelta(days=self.rng.randint(-3, 6)) if roll < pay_profile[0] else
                   due + timedelta(days=self.rng.randint(15, 50))
                   if roll < pay_profile[0] + pay_profile[1] else None)
        self.ap_invoices.append(dict(
            invoice_no=number, entity_code=entity, project_code=project, vendor_code=vendor,
            cost_category=category, invoice_date=invoice_date, due_date=due, net_aed=net,
            vat_aed=vat, total_aed=net + vat, paid_on=paid_on))
        self.post(invoice_date, entity, number, "Purchase invoice",
                  [(account, net, Decimal(0)), ("1400", vat, Decimal(0)),
                   ("2100", Decimal(0), net + vat)], project, category)
        if paid_on:
            kind = "construction_payment" if category in CONSTRUCTION else "payment"
            label = ("Contractor payments" if category in CONSTRUCTION else
                     "Sales commission" if category == "Sales commission" else "Supplier payments")
            self.cash.append(dict(day=paid_on, entity=entity, amount=-(net + vat), kind=kind,
                                  category=label, cp_type="Vendor", cp_code=vendor,
                                  cp_name=self.vendors[vendor]["vendor_name"], project=project,
                                  invoice=number))

    def build_project_costs(self):
        rng = self.rng
        for p in self.projects:
            if "progress" not in p:
                continue
            units = [u for u in self.units if u["project_code"] == p["code"]]
            budget = money(sum(u["list_price_aed"] for u in units) * Decimal("0.58"))
            start, end = p["progress"]
            first = p.get("cost_start", START)
            last = min(FINAL, p["handover"])
            months = list(month_starts(first, last))
            for category, share, account in BUDGET_SPLIT:
                line = money(budget * share)
                brought = money(line * Decimal(str(start)))
                actual_total = Decimal(0)
                if category != "Sales commission":
                    vendor = self.vendor(
                        f"V-{p['code']}-{category[:4].upper().strip()}",
                        f"{category} - {p['name']}", "Project contractor"
                        if category in CONSTRUCTION else "Marketing agency")
                    monthly = line * Decimal(str((end - start) / len(months)))
                    for month in months:
                        day = min(month + timedelta(days=rng.randint(18, 26)), last)
                        amount = money(monthly * Decimal(str(rng.uniform(0.8, 1.2))))
                        self.payable(p["entity"], vendor, category, account, day, amount,
                                     project=p["code"], terms=45 if category in CONSTRUCTION else 30,
                                     pay_profile=(0.84, 0.11))
                        actual_total += amount
                self.budgets.append(dict(project_code=p["code"], cost_category=category,
                                         budget_aed=line, brought_forward_aed=brought))

    # -- service businesses ----------------------------------------------------------
    def build_services(self):
        rng = self.rng
        months = list(month_starts(START, FINAL))

        def partial(month):
            return Decimal(str(min(FINAL.day, 28) / 28)) if month == months[-1] else Decimal(1)

        # Property management and facilities: monthly contracts.
        for entity, prefix, label, account, count, low, high, direct in [
                ("FPM", "PM", "Landlord account", "4100", 35, 9_000, 62_000, Decimal("0.14")),
                ("FFM", "FM", "Facilities client", "4300", 25, 28_000, 150_000, Decimal("0.58"))]:
            fees, clients = {}, max(4, round(count * max(self.scale, 0.3)))
            for index in range(1, clients + 1):
                code = self.customer(f"{prefix}{index:03d}", f"{label} {index:02d}", "Corporate")
                # Fewer clients at a small scale bill more each, so the business keeps its
                # size against its fixed payroll. At full scale the factor is exactly 1.
                fees[code] = rng.uniform(low, high) * (count / clients)
            supplier = self.vendor(f"V-{entity}-DIRECT", "Labour supply contractor"
                                   if entity == "FFM" else "Maintenance contractor", "Direct services")
            for month in months:
                billed = Decimal(0)
                for code, fee in fees.items():
                    net = money(Decimal(str(fee)) * partial(month))
                    day = month + timedelta(days=rng.randint(0, 3))
                    if day > FINAL:
                        continue
                    due = day + timedelta(days=30)
                    self.receivable(entity, code, "Service fee", account, day, due, net,
                                    Decimal("0.05"), self.receipt_date(day, due, (0.72, 0.2, 0.06)))
                    billed += net
                self.payable(entity, supplier, "Direct services", "5200",
                             month + timedelta(days=24), billed * direct)

        # Hospitality: weekly settlements by channel. Planted case: a refurbishment closes
        # part of the property from October 2026, so the quarter runs at a loss.
        channels = [("Online travel agencies", 0.34), ("Corporate bookings", 0.22),
                    ("Card settlements", 0.26), ("Events and banqueting", 0.10),
                    ("Walk-in food and beverage", 0.08)]
        for index, (name, _) in enumerate(channels, 1):
            self.customer(f"HO{index:03d}", name, "Hospitality channel")
        supplies = self.vendor("V-FHO-SUPPLY", "Food and beverage suppliers", "Direct services")
        refurb = self.vendor("V-FHO-REFURB", "Fit-out contractor", "Refurbishment")
        day = START + timedelta(days=(7 - START.weekday()) % 7)
        monthly_cost = defaultdict(Decimal)
        while day <= FINAL:
            closed = Decimal("0.45") if day >= date(2026, 10, 1) else Decimal(1)
            week = Decimal(str(3_050_000 / 4.33 * SEASON[day.month] * rng.uniform(0.93, 1.07))) * closed
            for index, (name, share) in enumerate(channels, 1):
                net = money(week * Decimal(str(share)))
                due = day + timedelta(days=14)
                self.receivable("FHO", f"HO{index:03d}", "Rooms and food", "4200", day, due, net,
                                Decimal("0.05"), self.receipt_date(day, due, (0.93, 0.07, 0.0)))
            monthly_cost[date(day.year, day.month, 1)] += week * Decimal("0.31")
            day += timedelta(days=7)
        for month, cost in monthly_cost.items():
            self.payable("FHO", supplies, "Direct services", "5200", month + timedelta(days=25), cost)
        self.payable("FHO", refurb, "Refurbishment", "6500", date(2026, 10, 12), 1_950_000,
                     terms=30, pay_profile=(1.0, 0.0))
        self.payable("FHO", refurb, "Refurbishment", "6500", date(2026, 11, 9), 1_150_000,
                     terms=30, pay_profile=(1.0, 0.0))

        # Trading: many small invoices, thin margin.
        customers = [self.customer(f"TR{i:03d}", f"Trade customer {i:02d}", "Trade")
                     for i in range(1, max(5, round(30 * max(self.scale, 0.3))) + 1)]
        suppliers = [self.vendor(f"V-FTR-{i:02d}", f"Trade supplier {i:02d}", "Goods")
                     for i in range(1, 9)]
        per_month = max(6, round(40 * max(self.scale, 0.3)))
        for month in months:
            sold = Decimal(0)
            for _ in range(round(per_month * float(partial(month)))):
                net = money(rng.uniform(20_000, 250_000) * 40 / per_month)
                day = month + timedelta(days=rng.randint(0, 27))
                if day > FINAL:
                    continue
                due = day + timedelta(days=45)
                self.receivable("FTR", rng.choice(customers), "Goods", "4400", day, due, net,
                                Decimal("0.05"), self.receipt_date(day, due, (0.68, 0.22, 0.07)))
                sold += net
            for supplier in rng.sample(suppliers, 4):
                self.payable("FTR", supplier, "Goods", "5300", month + timedelta(days=rng.randint(3, 20)),
                             sold * Decimal("0.82") / 4)

        # Contracting: new division from 2026. Mobilisation purchases put it in a VAT
        # refund position in the first half of the year.
        clients = [self.customer(f"CN{i:03d}", f"Contract client {i:02d}", "Corporate")
                   for i in range(1, 4)]
        subs = [self.vendor(f"V-FCN-{i:02d}", name, "Subcontractor") for i, name in enumerate(
            ["Structural subcontractor", "Plant and equipment supplier", "Building materials supplier",
             "Labour supply contractor - sites"], 1)]
        for month in month_starts(date(2026, 1, 1), FINAL):
            index = month.month
            revenue = Decimal(0) if index == 1 else Decimal(str(900_000 * (index - 1))) * partial(month)
            if revenue:
                for client in clients:
                    day = month + timedelta(days=9)
                    if day > FINAL:
                        continue
                    due = day + timedelta(days=45)
                    self.receivable("FCN", client, "Progress billing", "4500", day, due,
                                    money(revenue / 3 * Decimal(str(rng.uniform(0.9, 1.1)))),
                                    Decimal("0.05"), self.receipt_date(day, due, (0.6, 0.3, 0.08)))
            cost = revenue * Decimal("0.80") + (Decimal(1_700_000) if index <= 4 else Decimal(150_000))
            if index == 5:
                # Plant bought for the new division: a large input VAT claim in the second quarter.
                self.payable("FCN", subs[1], "Plant and equipment", "1500",
                             date(2026, 5, 14), 9_400_000, terms=30, pay_profile=(1.0, 0.0))
            for sub in subs:
                self.payable("FCN", sub, "Subcontract and materials", "5200",
                             month + timedelta(days=rng.randint(6, 14)), cost / 4, terms=30)

        # UK: a few post-handover instalments are already generated; add running costs.
        uk = self.vendor("V-FPUK-AGENT", "UK managing agent", "Professional services")
        for month in months:
            self.payable("FPUK", uk, "Professional fees", "6300", month + timedelta(days=10),
                         rng.uniform(95_000, 140_000), vat_rate=Decimal(0))

    def build_overheads(self):
        rng = self.rng
        payroll = {"FPD": 1_850_000, "FPUK": 210_000, "FCN": 640_000, "FPM": 560_000,
                   "FHO": 930_000, "FFM": 470_000, "FTR": 310_000}
        overheads = [("Rent and utilities", "6100", "Landlord and utilities", 0.11),
                     ("Marketing", "6200", "Marketing agency", 0.07),
                     ("Professional fees", "6300", "Audit and advisory firm", 0.05),
                     ("IT and software", "6400", "IT services provider", 0.04)]
        for entity, base in payroll.items():
            first = date(2026, 1, 1) if entity == "FCN" else START
            for month in month_starts(first, FINAL):
                pay_day = date(month.year, month.month, 27)
                if pay_day <= FINAL:
                    amount = money(base * rng.uniform(0.98, 1.03))
                    self.cash.append(dict(day=pay_day, entity=entity, amount=-amount, kind="payroll",
                                          category="Payroll", cp_type="Employees", cp_code=None,
                                          cp_name="Employees", project=None, gl="6000",
                                          doc=self.number("PAY")))
                if entity == "FPUK":
                    continue
                for category, account, vendor_name, share in overheads:
                    vendor = self.vendor(f"V-{entity}-{account}", f"{vendor_name} - {entity}", "Overheads")
                    factor = 3.2 if (entity == "FPD" and account == "6200") else 1
                    self.payable(entity, vendor, category, account,
                                 month + timedelta(days=rng.randint(2, 12)),
                                 base * share * factor * rng.uniform(0.9, 1.12))
                charge_day = month_end(month)
                if charge_day <= FINAL:
                    self.cash.append(dict(day=charge_day, entity=entity,
                                          amount=-money(rng.uniform(900, 4200)), kind="charges",
                                          category="Bank charges", cp_type="Bank", cp_code=None,
                                          cp_name="Bank", project=None, gl="6900",
                                          doc=self.number("BCH")))

    # -- VAT ---------------------------------------------------------------------------
    def build_vat(self):
        position = defaultdict(lambda: [Decimal(0), Decimal(0)])
        for entry in self.gl:
            if entry["account_code"] in ("2300", "1400"):
                quarter = date(entry["posting_date"].year, (entry["posting_date"].month - 1) // 3 * 3 + 1, 1)
                slot = position[(entry["entity_code"], quarter)]
                if entry["account_code"] == "2300":
                    slot[0] += entry["credit_aed"] - entry["debit_aed"]
                else:
                    slot[1] += entry["debit_aed"] - entry["credit_aed"]
        for entity in [e["code"] for e in self.entities if e["currency"] == "AED"]:
            first = date(2026, 1, 1) if entity == "FCN" else START
            for quarter in quarter_starts(first, FINAL):
                end = month_end(date(quarter.year, quarter.month + 2, 1))
                due = date(end.year + (end.month == 12), end.month % 12 + 1, 28)
                output, inputs = position[(entity, quarter)]
                filed_net = output - inputs
                # Planted: a credit note posted after the return was filed.
                if entity == "FTR" and quarter == date(2026, 7, 1):
                    filed_net += Decimal("12400.00")
                self.vat_returns.append(dict(
                    return_id=f"VAT-{entity}-{quarter.year}Q{(quarter.month - 1) // 3 + 1}",
                    entity_code=entity, tax_period=f"{quarter.year}-Q{(quarter.month - 1) // 3 + 1}",
                    period_start=quarter, period_end=end, due_date=due, output=output,
                    inputs=inputs, filed_net=filed_net, filed_on=due - timedelta(days=4),
                    settled_on=due - timedelta(days=1) if filed_net >= 0
                    else due + timedelta(days=62),
                    # Planted: the contracting division's second-quarter refund is blocked.
                    blocked_from=date(2026, 9, 10)
                    if entity == "FCN" and quarter == date(2026, 4, 1) else None))
        for item in self.vat_returns:
            if item["settled_on"] > FINAL or item["blocked_from"]:
                continue
            net = item["output"] - item["inputs"]
            if not net:
                continue
            self.cash.append(dict(
                day=item["settled_on"], entity=item["entity_code"], amount=-net, kind="vat",
                category="VAT paid" if net > 0 else "VAT refund received", cp_type="Tax authority",
                cp_code=None, cp_name="Federal Tax Authority", project=None, vat=item,
                doc=item["return_id"]))

    # -- cash: assign bank accounts, fund shortfalls, post to the ledger -------------------
    def settle_cash(self):
        rng = self.rng
        accounts = {a["bank_account_code"]: a for a in self.bank_accounts}
        balance = {code: a["opening_balance_aed"] for code, a in accounts.items()}
        escrow = {a["project_code"]: code for code, a in accounts.items()
                  if a["account_type"] == "Escrow"}
        floors = {"FPD": Decimal(6_000_000)}
        lot = {"FPD": Decimal(10_000_000)}
        # Planted: unidentified receipts on the hospitality account, never posted to the ledger.
        for _ in range(12):
            self.cash.append(dict(
                day=date(2026, 10, 25) + timedelta(days=rng.randint(0, 20)), entity="FHO",
                amount=money(rng.uniform(5_000, 42_000)), kind="unidentified",
                category="Unidentified receipts", cp_type=None, cp_code=None, cp_name=None,
                project=None))
        order = {id(e): i for i, e in enumerate(self.cash)}
        for event in sorted(self.cash, key=lambda e: (e["day"], order[id(e)])):
            if event["day"] > FINAL or event["day"] < START:
                continue
            entity, project, amount = event["entity"], event["project"], event["amount"]
            operating = "OP-FPD-01" if entity == "FPD" else f"OP-{entity}-01"
            code = operating
            if entity == "FPD":
                if event["kind"] == "collection" and project in escrow:
                    code = escrow[project]
                elif (event["kind"] == "construction_payment" and project in escrow
                      and balance[escrow[project]] + amount >= 0):
                    code = escrow[project]
                elif event["kind"] in ("payroll", "charges"):
                    code = "OP-FPD-02"
            floor = floors.get(entity, Decimal(400_000))
            if amount < 0 and accounts[code]["account_type"] == "Operating" \
                    and balance[code] + amount < floor:
                unit = lot.get(entity, Decimal(1_000_000))
                needed = floor - (balance[code] + amount)
                funding = ((needed // unit) + 1) * unit
                self.bank_line(event["day"], code, funding, "Shareholder funding", "Shareholder",
                               None, "Group treasury", None, self.number("FND"),
                               [(accounts[code]["gl_account_code"], funding, Decimal(0)),
                                ("2500", Decimal(0), funding)], "Funding")
                balance[code] += funding
            gl_bank = accounts[code]["gl_account_code"]
            kind = event["kind"]
            if kind == "collection":
                doc = self.number("RC")
                self.ar_receipts.append(dict(receipt_no=doc, invoice_no=event["invoice"],
                                             entity_code=entity, receipt_date=event["day"],
                                             amount_aed=amount, bank_account_code=code))
                lines, source = [(gl_bank, amount, Decimal(0)), ("1200", Decimal(0), amount)], "Receipt"
            elif kind in ("payment", "construction_payment"):
                doc = self.number("PV")
                self.ap_payments.append(dict(payment_no=doc, invoice_no=event["invoice"],
                                             entity_code=entity, payment_date=event["day"],
                                             amount_aed=-amount, bank_account_code=code))
                lines, source = [("2100", -amount, Decimal(0)), (gl_bank, Decimal(0), -amount)], "Payment"
            elif kind in ("payroll", "charges"):
                doc = event["doc"]
                lines = [(event["gl"], -amount, Decimal(0)), (gl_bank, Decimal(0), -amount)]
                source = "Payroll" if kind == "payroll" else "Bank charges"
            elif kind == "vat":
                item, doc, source = event["vat"], event["doc"], "VAT settlement"
                lines = [("2300", item["output"], Decimal(0)), ("1400", Decimal(0), item["inputs"])]
                lines.append((gl_bank, Decimal(0), -amount) if amount < 0
                             else (gl_bank, amount, Decimal(0)))
            else:
                doc, lines, source = None, None, None
            self.bank_line(event["day"], code, amount, event["category"], event["cp_type"],
                           event["cp_code"], event["cp_name"], project, doc, lines, source)
            balance[code] += amount

    def bank_line(self, day, code, amount, category, cp_type, cp_code, cp_name, project, doc,
                  lines, source):
        account = next(a for a in self.bank_accounts if a["bank_account_code"] == code)
        number = self.number("BT")
        # Accounts are reconciled weekly. Planted: the hospitality account has not been
        # reconciled since the week of 17 October 2026.
        reconciled = day + timedelta(days=(6 - day.weekday()) + 3)
        if code == "OP-FHO-01" and day > date(2026, 10, 17):
            reconciled = None
        if doc is None:
            reconciled = None
        self.bank_txns.append(dict(
            txn_id=number, bank_account_code=code, entity_code=account["entity_code"],
            txn_date=day, description=f"{category} - {cp_name}" if cp_name else category,
            amount_aed=money(amount), cash_flow_category=category, counterparty_type=cp_type,
            counterparty_code=cp_code, counterparty_name=cp_name, project_code=project,
            matched_doc_no=doc, reconciled_on=reconciled))
        if lines:
            self.post(day, account["entity_code"], doc, source, lines, project, category)

    def build(self):
        self.build_master()
        self.build_sales()
        self.build_instalment_billing()
        self.build_project_costs()
        self.build_services()
        self.build_overheads()
        self.build_vat()
        self.settle_cash()
        # Planted: a manual journal hits the payables control account and is reversed a week
        # later, so the subledger and the ledger disagree on the middle load only.
        for day, sign in [(date(2026, 11, 6), 1), (date(2026, 11, 12), -1)]:
            amount = Decimal("184500.00")
            lines = [("6300", amount, Decimal(0)), ("2100", Decimal(0), amount)]
            if sign < 0:
                lines = [("2100", amount, Decimal(0)), ("6300", Decimal(0), amount)]
            self.post(day, "FPD", f"JV-2026-11-{day.day:02d}", "Manual journal", lines,
                      description="Accrual posted to control account" if sign > 0 else "Reversal")
        # Planted for Watch: three Lake Central invoices are marked disputed from 14 November.
        open_lkc = [i for i in self.ar_invoices if i["project_code"] == "LKC" and not i["paid_on"]]
        for invoice in open_lkc[:3]:
            invoice["disputed"] = True
        return self

    # -- one load --------------------------------------------------------------------------
    def tables(self, as_of):
        paid = defaultdict(Decimal)
        for r in self.ar_receipts:
            if r["receipt_date"] <= as_of:
                paid[r["invoice_no"]] += r["amount_aed"]

        def ar_status(invoice):
            if invoice["disputed"] and as_of >= date(2026, 11, 14):
                return "Disputed"
            received = paid[invoice["invoice_no"]]
            return "Paid" if received >= invoice["total_aed"] else "Part paid" if received else "Open"

        contracts = [c for c in self.contracts if c["contract_date"] <= as_of]
        live = {c["contract_no"] for c in contracts}
        gl = [g for g in self.gl if g["posting_date"] <= as_of]
        ar = [i for i in self.ar_invoices if i["invoice_date"] <= as_of]
        ap = [i for i in self.ap_invoices if i["invoice_date"] <= as_of]
        bank = [t for t in self.bank_txns if t["txn_date"] <= as_of]
        actual = defaultdict(Decimal)
        for invoice in ap:
            if invoice["project_code"]:
                actual[(invoice["project_code"], invoice["cost_category"])] += invoice["net_aed"]
        vat = []
        for item in self.vat_returns:
            if item["period_start"] > as_of:
                continue
            filed = item["filed_on"] <= as_of
            refund = item["filed_net"] < 0
            if as_of <= item["period_end"]:
                status = "Not due"
            elif not filed:
                status = "Open"
            elif item["blocked_from"] and as_of >= item["blocked_from"]:
                status = "Blocked"
            elif item["settled_on"] <= as_of and not item["blocked_from"]:
                status = "Refund received" if refund else "Paid"
            else:
                status = "Refund claimed" if refund else "Filed"
            vat.append(dict(
                return_id=item["return_id"], entity_code=item["entity_code"],
                tax_period=item["tax_period"], period_start=item["period_start"],
                period_end=item["period_end"], due_date=item["due_date"], status=status,
                filed_date=item["filed_on"] if filed else None,
                paid_date=item["settled_on"] if status in ("Paid", "Refund received") else None,
                filed_output_vat_aed=item["output"] if filed else None,
                filed_input_vat_aed=item["inputs"] if filed else None,
                filed_net_vat_aed=item["filed_net"] if filed else None,
                blocked_reason="Tax authority query on input VAT evidence for subcontractor invoices"
                if status == "Blocked" else None))
        close = []
        for entity in self.entities:
            first = date(2026, 1, 1) if entity["code"] == "FCN" else START
            for month in month_starts(first, as_of):
                if month_end(month) > as_of:
                    continue
                days = 17 if entity["code"] == "FHO" and month >= date(2026, 10, 1) else \
                    11 if entity["code"] in ("FCN", "FHO") else 8
                closed = month_end(month) + timedelta(days=days)
                if entity["code"] == "FHO" and month >= date(2026, 10, 1):
                    closed = FINAL + timedelta(days=30)
                close.append(dict(entity_code=entity["code"], period_month=month,
                                  status="Closed" if closed <= as_of else "Open",
                                  closed_date=closed if closed <= as_of else None))
        open_ar = sum(i["total_aed"] for i in ar) - sum(paid.values())
        open_ap = sum(i["total_aed"] for i in ap) - sum(
            p["amount_aed"] for p in self.ap_payments if p["payment_date"] <= as_of)
        statement = sum(a["opening_balance_aed"] for a in self.bank_accounts) + sum(
            t["amount_aed"] for t in bank)
        controls = [
            dict(control_id="trial_balance_debits", source_report="ERP trial balance",
                 expected_aed=sum(g["debit_aed"] for g in gl)),
            dict(control_id="receivables_subledger", source_report="ERP receivables ageing report",
                 expected_aed=open_ar),
            dict(control_id="payables_subledger", source_report="ERP payables ageing report",
                 expected_aed=open_ap),
            dict(control_id="bank_statement_closing", source_report="Bank statements",
                 expected_aed=statement),
        ]
        sold = {c["unit_code"] for c in contracts}
        return {
            "entities": [dict(entity_code=e["code"], entity_name=e["name"], business=e["business"],
                              country=e["country"], currency=e["currency"]) for e in self.entities],
            "projects": [dict(project_code=p["code"], project_name=p["name"], entity_code=p["entity"],
                              location=p["location"], project_type=p["type"], status=p["status"],
                              launch_date=p["launch"], handover_date=p["handover"],
                              total_units=p["unit_count"]) for p in self.projects],
            "units": [dict(unit_code=u["unit_code"], project_code=u["project_code"],
                           unit_type=u["unit_type"], floor=u["floor"], area_sqft=u["area_sqft"],
                           list_price_aed=u["list_price_aed"],
                           status="Sold" if u["unit_code"] in sold else "Available")
                      for u in self.units],
            "customers": list(self.customers.values()),
            "vendors": list(self.vendors.values()),
            "accounts": [dict(account_code=c, account_name=n, account_class=k, statement_line=s)
                         for c, n, k, s in ACCOUNTS]
                        + [dict(account_code=a["gl_account_code"],
                                account_name="Bank - " + a["account_label"], account_class="Asset",
                                statement_line=None) for a in self.bank_accounts],
            "bank_accounts": self.bank_accounts,
            "people": [dict(person_code=p["code"], person_name=p["name"], title=p["title"],
                            department=p["department"], businesses=p["businesses"],
                            projects=p["projects"], persona=str(p["persona"]).lower())
                       for p in self.people],
            "gl_entries": gl,
            "sale_contracts": contracts,
            "installments": [i for i in self.installments if i["contract_no"] in live],
            "ar_invoices": [dict({k: v for k, v in i.items() if k not in ("paid_on", "disputed")},
                                 status=ar_status(i)) for i in ar],
            "ar_receipts": [r for r in self.ar_receipts if r["receipt_date"] <= as_of],
            "ap_invoices": [dict({k: v for k, v in i.items() if k != "paid_on"},
                                 **({"retention_pct": "5"} if as_of >= FINAL else {})) for i in ap],
            "ap_payments": [p for p in self.ap_payments if p["payment_date"] <= as_of],
            "bank_transactions": [dict({k: v for k, v in t.items() if k != "reconciled_on"},
                                       reconciled_date=t["reconciled_on"]
                                       if t["reconciled_on"] and t["reconciled_on"] <= as_of else None)
                                  for t in bank],
            "project_budgets": [dict(b, committed_aed=min(
                b["budget_aed"], money((b["brought_forward_aed"] + actual[
                    (b["project_code"], b["cost_category"])]) * Decimal("1.12"))))
                for b in self.budgets],
            "vat_returns": vat,
            "period_close": close,
            "control_totals": controls,
        }


def write_load(folder, tables, as_of, label):
    folder.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        if not rows:
            raise ValueError(f"Sample ledger produced no rows for {name}")
        with (folder / f"{name}.csv").open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            for row in rows:
                writer.writerow({k: "" if v is None else v for k, v in row.items()})
    (folder / "load.yaml").write_text(yaml.safe_dump(
        {"as_of": as_of.isoformat(), "label": label, "source": "Sample ledger generator",
         "sample": True}))


def generate(target, scale=1.0):
    ledger = Ledger(scale).build()
    for as_of, label in LOADS:
        folder = target / f"load_{as_of.isoformat()}"
        if folder.exists():
            shutil.rmtree(folder)
        write_load(folder, ledger.tables(as_of), as_of, label)
    return ledger


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", default=str(ROOT / "data/input"))
    parser.add_argument("--scale", type=float, default=1.0,
                        help="Fraction of units and customers; tests use a small value.")
    args = parser.parse_args()
    built = generate(Path(args.target), args.scale)
    print(f"Wrote {len(LOADS)} loads to {args.target}: {len(built.gl)} ledger lines, "
          f"{len(built.ar_invoices)} sales invoices, {len(built.ap_invoices)} purchase invoices, "
          f"{len(built.bank_txns)} bank lines.")
