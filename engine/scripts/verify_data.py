"""Verify every published load against its CSV files, independently of SQL.

For each load: find its folder by the file hashes stored with the batch, recompute every
catalogue KPI with app.oracle (ungrouped, by business and by project) and compare it with the
compiler's figure, and recompute the reconciliation controls. Writes
artifacts/test-results/finance_verification.json and exits non-zero on any difference.

Usage: uv run python -m scripts.verify_data
"""

import hashlib
import json
import sys
import time
from decimal import Decimal
from pathlib import Path

from app.config import settings
from app.db import all_rows, publications
from app.domain import model_for
from app.ingestion import CONTRACT, load_folders
from app.oracle import MEASURES, NOT_COVERED, FinanceOracle
from app.platform.actor import acting_as, system_actor
from app.semantic_model import run_request

FULL_ACCESS = {"allowed_businesses": "*", "allowed_projects": "*"}
OUTPUT = Path("artifacts/test-results/finance_verification.json")


def number(value):
    return None if value is None else Decimal(str(value))


def folder_hashes(folder):
    return {name: hashlib.sha256((folder / f"{name}.csv").read_bytes()).hexdigest()
            for name in CONTRACT if (folder / f"{name}.csv").exists()}


def match_folder(batch_files, folders):
    wanted = {name: info["sha256"] for name, info in batch_files.items()}
    for folder, hashes in folders.items():
        if hashes == wanted:
            return folder
    return None


def compare_kpis(pub, oracle, model):
    differences, checked = [], 0
    for measure_id in MEASURES:
        series = MEASURES[measure_id][1] == "series"
        view = model.measures[measure_id]["view"]
        cuts = [[]] + [[d] for d in ("business", "project") if model.dimension_column(view, d)]
        for cut in cuts:
            group_by = cut + (["month"] if series else [])
            data = run_request(pub, {"measures": [measure_id], "group_by": group_by}, {},
                               scope=FULL_ACCESS)
            column = measure_id.lower()
            if group_by:
                got = {tuple(r[d] for d in group_by): number(r[column]) for r in data["rows"]}
                want = {k: number(v) for k, v in oracle.value(measure_id,
                                                               group_by=group_by).items()}
            else:
                got = number(data["rows"][0][column]) if data["rows"] else None
                want = number(oracle.value(measure_id))
            checked += 1
            if got != want or data["truncated"]:
                differences.append({"measure": measure_id, "group_by": group_by,
                                    "sql": _plain(got), "oracle": _plain(want),
                                    "truncated": data["truncated"]})
    return checked, differences


def compare_controls(pub, oracle):
    stored = {r["control_id"]: r for r in all_rows(
        "SELECT control_id,expected_aed,actual_aed,status FROM ops.control_results WHERE batch_id=:b",
        {"b": pub["batch_id"]})}
    expected = oracle.controls()
    differences = []
    for control_id, want in expected.items():
        row = stored.get(control_id)
        if not row or row["status"] != want["status"] or row["expected_aed"] != want["expected"] \
                or row["actual_aed"] != want["actual"]:
            differences.append({"control": control_id, "stored": _plain(row and dict(row)),
                                "oracle": _plain(want)})
    if set(stored) - set(expected):
        differences.append({"control": sorted(set(stored) - set(expected)),
                            "stored": "not recomputed by the oracle"})
    return {k: v["status"] for k, v in expected.items()}, differences


def _plain(value):
    return json.loads(json.dumps(value, default=str))


def main():
    started = time.monotonic()
    folders = {folder: folder_hashes(folder) for folder in load_folders()}
    report = {"input_dir": str(settings().input_dir), "loads": [], "measures": len(MEASURES),
              "not_covered": NOT_COVERED, "ok": True}
    for pub in publications():
        entry = {"publication_id": str(pub["id"]), "as_of": str(pub["as_of"]),
                 "label": pub["label"]}
        folder = match_folder(pub["files"] or {}, folders)
        if folder is None:
            entry.update(ok=False, error="No load folder matches the file hashes of this batch.")
            report["loads"].append(entry)
            report["ok"] = False
            continue
        oracle = FinanceOracle(folder)
        if oracle.as_of != pub["as_of"]:
            entry.update(ok=False, error=f"load.yaml says {oracle.as_of}, the batch {pub['as_of']}.")
        checked, kpis = compare_kpis(pub, oracle, model_for(pub["semantic_version"]))
        statuses, controls = compare_controls(pub, oracle)
        entry.update(folder=str(folder), kpi_checks=checked, kpi_differences=kpis,
                     controls=statuses, control_differences=controls)
        entry["ok"] = entry.get("error") is None and not kpis and not controls
        report["ok"] = report["ok"] and entry["ok"]
        report["loads"].append(entry)
        print(f"{pub['as_of']}: {checked} KPI checks, {len(kpis)} differences; controls "
              f"{sum(s == 'pass' for s in statuses.values())}/{len(statuses)} pass, "
              f"{len(controls)} differences")
    if not report["loads"]:
        report.update(ok=False, error="Nothing is published.")
    report["seconds"] = round(time.monotonic() - started, 1)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(report, indent=2, default=str))
    print(("Verified" if report["ok"] else "DIFFERENCES FOUND") + f"; report in {OUTPUT}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    # The figures are read as the system: who may see what is not what this checks.
    with acting_as(system_actor("system:schedule")):
        sys.exit(main())
