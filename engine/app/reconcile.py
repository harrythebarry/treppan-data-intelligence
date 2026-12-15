"""Control totals checked at every load. A failed control marks its KPIs as under review."""

from sqlalchemy import text

from app.db import json_param

RECEIVABLES = ["AR_OPEN", "AR_OVERDUE", "AR_OVERDUE_90", "DSO"]
PAYABLES = ["AP_OPEN", "AP_OVERDUE", "AP_DUE_30", "DPO"]
CASH = ["CASH_BALANCE", "FREE_CASH", "RESTRICTED_CASH", "CASH_CLOSING", "FREE_CASH_CLOSING",
        "RESTRICTED_CASH_CLOSING"]
RESULT = ["REVENUE", "COST_OF_SALES", "GROSS_MARGIN", "GROSS_MARGIN_PCT", "OPERATING_COST",
          "NET_RESULT"]

SUBLEDGER_AR = """(SELECT COALESCE(SUM(total_aed),0) FROM analytics.fact_ar_invoice WHERE batch_id=:b)
 - (SELECT COALESCE(SUM(amount_aed),0) FROM analytics.fact_ar_receipt WHERE batch_id=:b)"""
SUBLEDGER_AP = """(SELECT COALESCE(SUM(total_aed),0) FROM analytics.fact_ap_invoice WHERE batch_id=:b)
 - (SELECT COALESCE(SUM(amount_aed),0) FROM analytics.fact_ap_payment WHERE batch_id=:b)"""
STATEMENT = """(SELECT COALESCE(SUM(opening_balance_aed),0) FROM analytics.dim_bank_account WHERE batch_id=:b)
 + (SELECT COALESCE(SUM(amount_aed),0) FROM analytics.fact_bank_txn WHERE batch_id=:b)"""
LEDGER = """(SELECT COALESCE(SUM({sign}*(debit_aed-credit_aed)),0) FROM analytics.fact_gl_entry
 WHERE batch_id=:b AND account_code {match})"""
FILE = "(SELECT expected_aed FROM analytics.fact_control_total WHERE batch_id=:b AND control_id='{id}')"

CONTROLS = [
    dict(id="trial_balance_balanced", label="Trial balance debits equal credits",
         source="General ledger", expected="0",
         actual="(SELECT COALESCE(SUM(debit_aed-credit_aed),0) FROM analytics.fact_gl_entry WHERE batch_id=:b)",
         measures=RESULT),
    dict(id="trial_balance_to_erp", label="Ledger total equals the ERP trial balance",
         source="ERP trial balance", expected=FILE.format(id="trial_balance_debits"),
         actual="(SELECT COALESCE(SUM(debit_aed),0) FROM analytics.fact_gl_entry WHERE batch_id=:b)",
         measures=RESULT),
    dict(id="receivables_to_erp", label="Receivables open items equal the ERP ageing report",
         source="ERP receivables ageing report", expected=FILE.format(id="receivables_subledger"),
         actual=SUBLEDGER_AR, measures=RECEIVABLES),
    dict(id="receivables_to_ledger", label="Receivables open items equal the control account",
         source="General ledger, account 1200",
         expected=LEDGER.format(sign=1, match="='1200'"), actual=SUBLEDGER_AR,
         measures=RECEIVABLES),
    dict(id="payables_to_erp", label="Payables open items equal the ERP ageing report",
         source="ERP payables ageing report", expected=FILE.format(id="payables_subledger"),
         actual=SUBLEDGER_AP, measures=PAYABLES),
    dict(id="payables_to_ledger", label="Payables open items equal the control account",
         source="General ledger, account 2100",
         expected=LEDGER.format(sign=-1, match="='2100'"), actual=SUBLEDGER_AP,
         measures=PAYABLES),
    dict(id="bank_to_statements", label="Bank balances equal the bank statements",
         source="Bank statements", expected=FILE.format(id="bank_statement_closing"),
         actual=STATEMENT, measures=CASH),
    dict(id="bank_to_ledger",
         label="Bank statements less the ledger equal the lines with no ledger document",
         source="General ledger, bank accounts",
         expected="""(SELECT COALESCE(SUM(amount_aed),0) FROM analytics.fact_bank_txn
                      WHERE batch_id=:b AND matched_doc_no IS NULL)""",
         actual=STATEMENT + " - " + LEDGER.format(
             sign=1, match="IN (SELECT gl_account_code FROM analytics.dim_bank_account WHERE batch_id=:b)"),
         measures=CASH),
]


def run_controls(conn, batch_id):
    results = []
    for control in CONTROLS:
        row = conn.execute(
            text(f"SELECT {control['expected']} AS expected, {control['actual']} AS actual"),
            {"b": batch_id}).mappings().one()
        if row["expected"] is None:
            raise ValueError(f"Control total missing from the extract: {control['id']}")
        difference = row["actual"] - row["expected"]
        result = dict(control_id=control["id"], label=control["label"],
                      source_report=control["source"], expected_aed=row["expected"],
                      actual_aed=row["actual"], difference_aed=difference,
                      status="pass" if difference == 0 else "fail",
                      measures=control["measures"])
        conn.execute(
            text("""INSERT INTO ops.control_results
                (batch_id,control_id,label,source_report,expected_aed,actual_aed,difference_aed,status,measures)
                VALUES(:b,:control_id,:label,:source_report,:expected_aed,:actual_aed,:difference_aed,
                       :status,CAST(:m AS jsonb))"""),
            dict(result, b=batch_id, m=json_param(control["measures"])))
        results.append(result)
    return results
