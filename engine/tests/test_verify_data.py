"""scripts/verify_data.py finds each load's folder by its hashes and fails on any difference."""

import json
from decimal import Decimal

from scripts import verify_data


def test_verify_data_passes_on_the_test_loads_and_fails_on_a_difference(loads, tmp_path,
                                                                         monkeypatch):
    output = tmp_path / "finance_verification.json"
    monkeypatch.setattr(verify_data, "OUTPUT", output)
    assert verify_data.main() == 0
    report = json.loads(output.read_text())
    assert report["ok"] and [x["as_of"] for x in report["loads"]] == [
        str(p["as_of"]) for p in loads]
    assert all(x["kpi_checks"] > 45 and not x["kpi_differences"] for x in report["loads"])
    assert [x["controls"]["payables_to_ledger"] for x in report["loads"]] == [
        "pass", "fail", "pass"]

    original = verify_data.FinanceOracle.value

    def off_by_a_fil(self, measure_id, *args, **kwargs):
        value = original(self, measure_id, *args, **kwargs)
        if measure_id == "AR_OPEN" and not kwargs.get("group_by"):
            return value + Decimal("0.01")
        return value

    monkeypatch.setattr(verify_data.FinanceOracle, "value", off_by_a_fil)
    assert verify_data.main() == 1
    report = json.loads(output.read_text())
    assert not report["ok"]
    assert all([d["measure"] for d in x["kpi_differences"]] == ["AR_OPEN"]
               for x in report["loads"])


def test_a_batch_whose_files_match_no_folder_is_reported(loads, tmp_path, monkeypatch):
    monkeypatch.setattr(verify_data, "OUTPUT", tmp_path / "out.json")
    monkeypatch.setattr(verify_data, "load_folders", lambda: [])
    assert verify_data.main() == 1
    report = json.loads((tmp_path / "out.json").read_text())
    assert all("No load folder matches" in x["error"] for x in report["loads"])
