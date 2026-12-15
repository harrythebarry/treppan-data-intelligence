"""The file contract: a bad load leaves nothing behind, a repeat is a no-op, Watch reports what
the context does not describe. Crafted loads here are imported but never published."""

import csv
import re
import shutil
from datetime import date
from decimal import Decimal

import pytest
import yaml
from sqlalchemy import text

from app.ingestion import CONTRACT, import_load

TABLES = [table for table, _ in CONTRACT.values()] + [
    "ops.batches", "ops.control_results", "ops.watch_items"]


def counts():
    from app.db import engine

    with engine("admin").connect() as conn:
        return {t: conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one() for t in TABLES}


def read(path):
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def write(path, rows, columns=None):
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns or list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture
def crafted(database, tmp_path):
    """A copy of the latest test load to change; `as_of` sets its date."""
    def make(name, as_of="2026-11-17"):
        folder = tmp_path / name
        shutil.copytree(database["input_dir"] / "load_2026-11-17", folder)
        meta = yaml.safe_load((folder / "load.yaml").read_text())
        (folder / "load.yaml").write_text(yaml.safe_dump(dict(meta, as_of=as_of, label=name)))
        return folder
    return make


@pytest.mark.parametrize("damage", ["missing_file", "missing_column", "empty_file",
                                    "bad_amount", "missing_control_total"])
def test_a_bad_load_stops_and_leaves_nothing_behind(crafted, damage):
    folder = crafted(damage)
    if damage == "missing_file":
        (folder / "ap_payments.csv").unlink()
    elif damage == "missing_column":
        rows = read(folder / "bank_transactions.csv")
        write(folder / "bank_transactions.csv",
              [{k: v for k, v in r.items() if k != "amount_aed"} for r in rows])
    elif damage == "empty_file":
        columns = list(read(folder / "vat_returns.csv")[0])
        write(folder / "vat_returns.csv", [], columns)
    elif damage == "bad_amount":  # fails inside the database, after the batch row is written
        rows = read(folder / "gl_entries.csv")
        rows[-1]["debit_aed"] = "twelve"
        write(folder / "gl_entries.csv", rows)
    else:  # fails in the controls, after every fact is copied
        rows = read(folder / "control_totals.csv")
        write(folder / "control_totals.csv", [r for r in rows if r["control_id"] != "payables_subledger"])
    before = counts()
    with pytest.raises(Exception) as error:
        import_load(folder)
    if damage in ("missing_file", "missing_column", "empty_file"):
        assert isinstance(error.value, ValueError)
        assert {"missing_file": "missing ap_payments.csv",
                "missing_column": "missing required columns: amount_aed",
                "empty_file": "vat_returns.csv has no rows"}[damage] in str(error.value)
    assert counts() == before


def test_reimporting_the_same_folder_is_a_no_op(database, loads):
    before = counts()
    again = import_load(database["input_dir"] / "load_2026-11-10")
    assert again["imported"] is False and again["id"] == loads[1]["batch_id"]
    assert counts() == before


def watch_items(batch_id):
    from app.db import all_rows

    return all_rows("SELECT kind, subject, detail, measures FROM ops.watch_items WHERE batch_id=:b",
                    {"b": batch_id})


def test_an_extra_column_is_accepted_and_reported_by_watch(crafted):
    folder = crafted("extra_column", as_of="2026-11-18")
    rows = read(folder / "bank_transactions.csv")
    write(folder / "bank_transactions.csv", [dict(r, value_date=r["txn_date"]) for r in rows])
    batch = import_load(folder)
    assert batch["imported"]
    items = watch_items(batch["id"])
    assert ("new_column", "bank_transactions.value_date") in {(i["kind"], i["subject"])
                                                             for i in items}
    assert batch["quality"]["rows"]["bank_transactions"] == len(rows)


def test_an_unmapped_account_code_raises_a_watch_item(crafted):
    folder = crafted("unmapped_account", as_of="2026-11-19")
    rows = read(folder / "gl_entries.csv")
    rows[0]["account_code"] = "9999"
    write(folder / "gl_entries.csv", rows)
    batch = import_load(folder)
    unmapped = [i for i in watch_items(batch["id"]) if i["kind"] == "unmapped_account"]
    assert len(unmapped) == 1 and "9999" in unmapped[0]["detail"]
    assert "NET_RESULT" in unmapped[0]["measures"]


def test_personas_are_upserted_and_a_failed_load_does_not_touch_them(crafted):
    from app.db import engine, one
    from app.identity import clear_cache

    original = one("SELECT title FROM app.personas WHERE id='cfo'")["title"]
    folder = crafted("renamed_title", as_of="2026-11-20")
    rows = read(folder / "people.csv")
    write(folder / "people.csv", [dict(r, title="Group CFO") if r["person_code"] == "cfo" else r
                                  for r in rows])
    broken = crafted("renamed_and_broken", as_of="2026-11-21")
    write(broken / "people.csv", [dict(r, title="Broken") if r["person_code"] == "cfo" else r
                                  for r in rows])
    (broken / "units.csv").unlink()
    try:
        with pytest.raises(ValueError):
            import_load(broken)
        assert one("SELECT title FROM app.personas WHERE id='cfo'")["title"] == original
        import_load(folder)
        assert one("SELECT title FROM app.personas WHERE id='cfo'")["title"] == "Group CFO"
        # The ledger's personas, plus the Data Administrator, which migration 012 adds and a
        # load leaves alone.
        assert one("SELECT COUNT(*) AS n FROM app.personas WHERE id<>'data_admin'")["n"] == sum(
            r["persona"] == "true" for r in rows)
        assert one("SELECT id FROM app.personas WHERE id='data_admin'")
    finally:
        with engine("admin").begin() as conn:
            conn.execute(text("UPDATE app.personas SET title=:t WHERE id='cfo'"), {"t": original})
        clear_cache()


def test_views_count_an_instalment_once_and_drill_shows_credit_balances(crafted):
    """A re-issued instalment invoice must not double the plan; an overpaid invoice is part of
    the receivables figure and of its drill."""
    from app.db import all_rows, analytics_connection
    from app.domain import registry_model

    folder = crafted("reissued_and_overpaid")
    invoices = read(folder / "ar_invoices.csv")
    receipts = read(folder / "ar_receipts.csv")
    paid = {r["invoice_no"] for r in receipts}
    original = next(i for i in invoices if i["installment_id"] and i["invoice_no"] in paid)
    reissue = dict(original, invoice_no="SI-REISSUE", invoice_date="2026-11-12")
    receipt = next(r for r in receipts if r["invoice_no"] == original["invoice_no"])
    write(folder / "ar_invoices.csv", invoices + [reissue])
    # A quarter whose VAT never reached the ledger still shows its return, at zero.
    vat_lines = {"2300", "1400"}
    ledger = read(folder / "gl_entries.csv")
    write(folder / "gl_entries.csv", [g for g in ledger if not (
        g["entity_code"] == "FTR" and g["account_code"] in vat_lines
        and "2025-01-01" <= g["posting_date"] <= "2025-03-31")])
    filed = next(r for r in read(folder / "vat_returns.csv") if r["return_id"] == "VAT-FTR-2025Q1")
    write(folder / "ar_receipts.csv", receipts + [
        dict(receipt, receipt_no="RC-REISSUE", invoice_no="SI-REISSUE"),
        dict(receipt, receipt_no="RC-OVERPAID", amount_aed="2500.00")])
    batch = import_load(folder)
    pub = {"batch_id": batch["id"], "as_of": date(2026, 11, 17)}
    full = {"allowed_businesses": "*", "allowed_projects": "*"}
    installment = next(r for r in read(folder / "installments.csv")
                       if r["installment_id"] == original["installment_id"])
    with analytics_connection(pub, scope=full) as conn:
        rows = all_rows("""SELECT due_aed, collected_aed, invoice_no FROM analytics.v_collections
                           WHERE installment_id = :i""",
                        {"i": original["installment_id"]}, conn)
        assert len(rows) == 1
        assert rows[0]["due_aed"] == rows[0]["collected_aed"] == Decimal(installment["amount_aed"])
        assert rows[0]["invoice_no"] == min(original["invoice_no"], "SI-REISSUE")
        planned = all_rows("SELECT SUM(due_aed) AS total FROM analytics.v_collections", {}, conn)
        assert planned[0]["total"] == sum(Decimal(r["amount_aed"])
                                          for r in read(folder / "installments.csv"))
        exposure = all_rows("SELECT SUM(uncollected_aed) AS total FROM analytics.v_project_exposure",
                            {}, conn)[0]["total"]
        shortfall = all_rows("SELECT SUM(shortfall_aed) AS total FROM analytics.v_collections",
                             {}, conn)[0]["total"]
        assert exposure == shortfall
        model = registry_model()
        for measure_id, measure in model.measures.items():
            match = re.fullmatch(r"SUM\((\w+)\)", measure["expression"])
            if not match or not measure.get("drill_where") or measure["kind"] == "series":
                continue
            where = f"WHERE ({measure['where']})" if measure.get("where") else ""
            both = f"{where} AND" if where else "WHERE"
            column, view = match.group(1), measure["view"]
            figure = all_rows(f"SELECT SUM({column}) AS v FROM analytics.{view} {where}",
                              {}, conn)[0]["v"]
            drilled = all_rows(f"SELECT SUM({column}) AS v FROM analytics.{view} {both} "
                               f"({measure['drill_where']})", {}, conn)[0]["v"]
            assert (drilled or 0) == (figure or 0), measure_id
        vat = all_rows("""SELECT output_vat_aed, input_vat_aed, net_vat_aed, variance_aed
                          FROM analytics.v_vat WHERE return_id = 'VAT-FTR-2025Q1'""", {}, conn)
        assert vat == [{"output_vat_aed": 0, "input_vat_aed": 0, "net_vat_aed": 0,
                        "variance_aed": -Decimal(filed["filed_net_vat_aed"])}]
        negative = all_rows("SELECT COUNT(*) AS n FROM analytics.v_receivables WHERE open_aed < 0",
                            {}, conn)[0]["n"]
        assert negative == 1
