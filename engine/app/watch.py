"""Watch: say so when a load contains something the business context does not describe."""

from sqlalchemy import text

from app.db import json_param

# file.column -> KPIs whose meaning depends on its values
ENUMERATIONS = {
    ("ar_invoices", "status"): ["AR_OPEN", "AR_OVERDUE", "AR_OVERDUE_90"],
    ("ar_invoices", "revenue_type"): ["REVENUE"],
    ("ap_invoices", "cost_category"): ["PROJECT_ACTUAL_COST", "COST_TO_COMPLETE"],
    ("bank_transactions", "cash_flow_category"): ["CASH_RECEIPTS", "CASH_PAYMENTS",
                                                  "NET_CASH_MOVEMENT"],
    ("vat_returns", "status"): ["VAT_BLOCKED", "VAT_REFUND_PENDING"],
    ("bank_accounts", "account_type"): ["FREE_CASH", "RESTRICTED_CASH"],
    ("projects", "status"): [],
}
FILE_MEASURES = {
    "ap_invoices": ["AP_OPEN", "AP_OVERDUE", "AP_DUE_30"],
    "ar_invoices": ["AR_OPEN", "AR_OVERDUE"],
    "gl_entries": ["REVENUE", "NET_RESULT"],
    "bank_transactions": ["CASH_BALANCE", "NET_CASH_MOVEMENT"],
}


def watch_load(conn, batch_id, files, tables, previous):
    items = []
    accounts = {row["account_code"] for row in tables["accounts"]}
    unmapped = sorted({row["account_code"] for row in tables["gl_entries"]} - accounts)
    if unmapped:
        items.append(dict(kind="unmapped_account", subject="gl_entries.account_code",
                          detail="Ledger lines use account codes with no mapping: "
                                 + ", ".join(unmapped[:10]),
                          measures=["REVENUE", "COST_OF_SALES", "OPERATING_COST", "NET_RESULT"]))
    if previous:
        before = previous["files"]
        for name, info in files.items():
            old = set(before.get(name, {}).get("columns", info["columns"]))
            for column in sorted(set(info["columns"]) - old):
                items.append(dict(kind="new_column", subject=f"{name}.{column}",
                                  detail=f"The extract {name}.csv has a new column, {column}. "
                                         "It is not loaded until its meaning is agreed.",
                                  measures=[]))
            for column in sorted(old - set(info["columns"])):
                items.append(dict(kind="removed_column", subject=f"{name}.{column}",
                                  detail=f"The extract {name}.csv no longer has the column {column}.",
                                  measures=FILE_MEASURES.get(name, [])))
        for (name, column), measures in ENUMERATIONS.items():
            table = {"ar_invoices": "analytics.fact_ar_invoice",
                     "ap_invoices": "analytics.fact_ap_invoice",
                     "bank_transactions": "analytics.fact_bank_txn",
                     "vat_returns": "analytics.fact_vat_return",
                     "bank_accounts": "analytics.dim_bank_account",
                     "projects": "analytics.dim_project"}[name]
            seen = set(conn.execute(
                text(f"SELECT DISTINCT {column} FROM {table} WHERE batch_id=:b"),
                {"b": previous["id"]}).scalars())
            now = {row[column] for row in tables[name] if row[column] != ""}
            for value in sorted(now - seen):
                count = sum(row[column] == value for row in tables[name])
                items.append(dict(
                    kind="new_value", subject=f"{name}.{column}",
                    detail=f"New value \"{value}\" in {name}.{column} on {count} "
                           f"record{'s' if count != 1 else ''}. No rule says how to treat it.",
                    measures=measures))
    for item in items:
        conn.execute(
            text("""INSERT INTO ops.watch_items(batch_id,kind,subject,detail,measures)
                    VALUES(:b,:kind,:subject,:detail,CAST(:m AS jsonb))"""),
            dict(item, b=batch_id, m=json_param(item["measures"])))
    return items
