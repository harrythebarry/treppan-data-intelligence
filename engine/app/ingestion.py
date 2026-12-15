"""Load finance extracts. One folder of CSV files is one load (batch).

The file contract below is what the real ERP extracts must satisfy. Extra columns are
accepted and reported by Watch; a missing required column stops the load.
"""

import csv
import hashlib
import json
from io import StringIO

import yaml
from sqlalchemy import text

from app.config import settings
from app.db import engine, json_param
from app.reconcile import run_controls
from app.watch import watch_load

# file -> (table, required columns in table order)
CONTRACT = {
    "entities": ("analytics.dim_entity",
                 ["entity_code", "entity_name", "business", "country", "currency"]),
    "projects": ("analytics.dim_project",
                 ["project_code", "project_name", "entity_code", "location", "project_type",
                  "status", "launch_date", "handover_date", "total_units"]),
    "units": ("analytics.dim_unit",
              ["unit_code", "project_code", "unit_type", "floor", "area_sqft", "list_price_aed",
               "status"]),
    "customers": ("analytics.dim_customer", ["customer_code", "customer_name", "segment"]),
    "vendors": ("analytics.dim_vendor", ["vendor_code", "vendor_name", "category"]),
    "accounts": ("analytics.dim_account",
                 ["account_code", "account_name", "account_class", "statement_line"]),
    "bank_accounts": ("analytics.dim_bank_account",
                      ["bank_account_code", "bank_name", "account_label", "entity_code",
                       "project_code", "account_type", "currency", "gl_account_code",
                       "opening_date", "opening_balance_aed"]),
    "people": ("analytics.dim_person",
               ["person_code", "person_name", "title", "department", "businesses", "projects",
                "persona"]),
    "gl_entries": ("analytics.fact_gl_entry",
                   ["entry_id", "doc_no", "posting_date", "entity_code", "account_code",
                    "project_code", "cost_centre", "description", "source", "debit_aed",
                    "credit_aed", "currency", "amount_local"]),
    "sale_contracts": ("analytics.fact_sale_contract",
                       ["contract_no", "unit_code", "project_code", "entity_code",
                        "customer_code", "contract_date", "broker", "contract_value_aed"]),
    "installments": ("analytics.fact_installment",
                     ["installment_id", "contract_no", "unit_code", "project_code",
                      "entity_code", "customer_code", "milestone", "due_date", "amount_aed"]),
    "ar_invoices": ("analytics.fact_ar_invoice",
                    ["invoice_no", "entity_code", "project_code", "unit_code", "customer_code",
                     "installment_id", "revenue_type", "invoice_date", "due_date", "status",
                     "net_aed", "vat_aed", "total_aed"]),
    "ar_receipts": ("analytics.fact_ar_receipt",
                    ["receipt_no", "invoice_no", "entity_code", "receipt_date", "amount_aed",
                     "bank_account_code"]),
    "ap_invoices": ("analytics.fact_ap_invoice",
                    ["invoice_no", "entity_code", "project_code", "vendor_code", "cost_category",
                     "invoice_date", "due_date", "net_aed", "vat_aed", "total_aed"]),
    "ap_payments": ("analytics.fact_ap_payment",
                    ["payment_no", "invoice_no", "entity_code", "payment_date", "amount_aed",
                     "bank_account_code"]),
    "bank_transactions": ("analytics.fact_bank_txn",
                          ["txn_id", "bank_account_code", "entity_code", "txn_date",
                           "description", "amount_aed", "cash_flow_category",
                           "counterparty_type", "counterparty_code", "counterparty_name",
                           "project_code", "matched_doc_no", "reconciled_date"]),
    "project_budgets": ("analytics.fact_project_budget",
                        ["project_code", "cost_category", "budget_aed", "committed_aed",
                         "brought_forward_aed"]),
    "vat_returns": ("analytics.fact_vat_return",
                    ["return_id", "entity_code", "tax_period", "period_start", "period_end",
                     "due_date", "status", "filed_date", "paid_date", "filed_output_vat_aed",
                     "filed_input_vat_aed", "filed_net_vat_aed", "blocked_reason"]),
    "period_close": ("analytics.fact_period_close",
                     ["entity_code", "period_month", "status", "closed_date"]),
    "control_totals": ("analytics.fact_control_total",
                       ["control_id", "source_report", "expected_aed"]),
}


def load_folders():
    root = settings().input_dir
    folders = [p for p in root.glob("*") if p.is_dir() and (p / "load.yaml").exists()]
    return sorted(folders, key=lambda p: yaml.safe_load((p / "load.yaml").read_text())["as_of"])


def read_load(folder):
    meta = yaml.safe_load((folder / "load.yaml").read_text())
    files, tables = {}, {}
    for name, (_, required) in CONTRACT.items():
        path = folder / f"{name}.csv"
        if not path.exists():
            raise ValueError(f"Load {folder.name} is missing {name}.csv")
        payload = path.read_bytes()
        reader = csv.DictReader(StringIO(payload.decode("utf-8-sig"), newline=""))
        columns = reader.fieldnames or []
        missing = [c for c in required if c not in columns]
        if missing or len(columns) != len(set(columns)):
            raise ValueError(f"{name}.csv is missing required columns: {', '.join(missing)}")
        rows = list(reader)
        if not rows:
            raise ValueError(f"{name}.csv has no rows; an empty extract requires review.")
        files[name] = {"sha256": hashlib.sha256(payload).hexdigest(), "columns": columns,
                       "rows": len(rows)}
        tables[name] = rows
    return meta, files, tables


def copy_rows(raw, table, columns, batch_id, rows):
    statement = f"COPY {table} (batch_id,{','.join(columns)}) FROM STDIN"
    with raw.cursor() as cursor, cursor.copy(statement) as copy:
        for row in rows:
            copy.write_row([str(batch_id)] + [row[c] if row[c] != "" else None for c in columns])


def fingerprint_of(files):
    """One load's identity: the hashes of its files. The same files are never imported twice."""
    return hashlib.sha256(
        json.dumps({k: v["sha256"] for k, v in files.items()}, sort_keys=True).encode()
    ).hexdigest()


def import_load(folder):
    meta, files, tables = read_load(folder)
    fingerprint = fingerprint_of(files)
    with engine("admin").begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('syncra-import'))"))
        existing = conn.execute(
            text("SELECT id,as_of,label,quality FROM ops.batches WHERE fingerprint=:f AND state='ready'"),
            {"f": fingerprint},
        ).mappings().first()
        if existing:
            return dict(existing, imported=False)
        previous = conn.execute(
            text("""SELECT id,files FROM ops.batches WHERE state='ready' AND as_of<:a
                    ORDER BY as_of DESC LIMIT 1"""), {"a": meta["as_of"]}).mappings().first()
        batch_id = conn.execute(
            text("""INSERT INTO ops.batches(id,fingerprint,state,files,quality,as_of,label,source_as_of)
                    VALUES(gen_random_uuid(),:f,'ready',CAST(:files AS jsonb),'{}',:a,:l,
                           CAST(:a AS date)) RETURNING id"""),
            {"f": fingerprint, "files": json_param(files), "a": meta["as_of"],
             "l": meta.get("label") or folder.name},
        ).scalar_one()
        raw = conn.connection.driver_connection
        for name, (table, columns) in CONTRACT.items():
            copy_rows(raw, table, columns, batch_id, tables[name])
        # Fresh statistics before the first query: without them the planner takes the new
        # load for one row and the views fall into nested loops that exceed the timeout.
        for table, _ in CONTRACT.values():
            conn.execute(text(f"ANALYZE {table}"))
        controls = run_controls(conn, batch_id)
        watch = watch_load(conn, batch_id, files, tables, previous)
        quality = {
            "sample": bool(meta.get("sample")),
            "source": meta.get("source", "Finance extracts"),
            "rows": {name: info["rows"] for name, info in files.items()},
            "controls_passed": sum(c["status"] == "pass" for c in controls),
            "controls_total": len(controls),
            "watch_items": len(watch),
        }
        conn.execute(text("UPDATE ops.batches SET quality=CAST(:q AS jsonb) WHERE id=:id"),
                     {"q": json_param(quality), "id": batch_id})
        people = [p for p in tables["people"] if p["persona"].lower() == "true"]
        for order, person in enumerate(people):
            conn.execute(
                text("""INSERT INTO app.personas(id,name,title,department,businesses,projects,sort_order)
                        VALUES(:id,:name,:title,:dept,CAST(:b AS jsonb),CAST(:p AS jsonb),:o)
                        ON CONFLICT(id) DO UPDATE SET name=EXCLUDED.name,title=EXCLUDED.title,
                          department=EXCLUDED.department,businesses=EXCLUDED.businesses,
                          projects=EXCLUDED.projects,sort_order=EXCLUDED.sort_order"""),
                {"id": person["person_code"], "name": person["person_name"],
                 "title": person["title"], "dept": person["department"], "o": order,
                 "b": json_param(None if person["businesses"] == "*"
                                 else person["businesses"].split("|")),
                 "p": json_param(None if person["projects"] == "*"
                                 else person["projects"].split("|"))})
    return {"id": batch_id, "as_of": meta["as_of"], "label": meta.get("label"),
            "quality": quality, "imported": True}


def import_data():
    """Import every load folder, oldest first. Returns the batches in as-of order."""
    folders = load_folders()
    if not folders:
        raise ValueError("No load folders found. Run `python -m app.cli sample` or supply extracts.")
    return [import_load(folder) for folder in folders]
