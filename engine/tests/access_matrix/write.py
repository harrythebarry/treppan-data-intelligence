"""Write the matrix again from the running product: tests/access_matrix/matrix.json, and the page people read,
docs/acceptance/access-matrix.md.

    cd engine && uv run python -m tests.access_matrix.write

It runs `test_the_rows_are_what_the_product_answers` with writing on, on the tests' own database. Read the difference
before you commit it: a word that changed is a person who reads more, or less, than before."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from tests.access_matrix.people import ROLES

ENGINE = Path(__file__).resolve().parents[2]
PAGE = ENGINE.parent / "docs" / "acceptance" / "access-matrix.md"
SIGN = {"yes": "yes", "cut": "cut", "none": "none", "no": "-", "error": "error"}
PARTS = (("/api/data/v1/", "The product API, `/api/data/v1`"), ("/api/v1/", "The engine API, `/api/v1`"),
         ("", "Everything else"))


def page(rows: dict[str, dict]) -> str:
    out = ["# Who may ask for what", "",
           "Every route of the engine, asked as every role. Written by `python -m tests.access_matrix.write` from the live "
           "route list and the product's own answers; do not edit it. The tests in `engine/tests/access_matrix` fail when "
           "a route has no row or a row is no longer true.", "",
           "| Word | What it means |", "|---|---|",
           "| yes | Answered as it is for the group CFO. For a change: the role may ask; the object then decides (its owner, "
           "its members, the figure it is on). |",
           "| cut | Answered with what this person's access covers: fewer rows, no figures, or their own things. |",
           "| none | The CFO's object does not exist for them. Where the CFO has `none` too, this run had no such object. |",
           "| - | Refused: not in their role, or the figure is outside their access. |", "",
           "| Column | Who | What the role opens |", "|---|---|---|"]
    out += [f"| {title} | {person or 'nobody'} | {says} |" for title, person, says in ROLES.values()]
    out += ["", "An object in this run belongs to the CFO, except one room, which the finance manager owns and the CFO is in. "
            "Figures are asked for the whole group unless the route says otherwise.", ""]
    left = dict(sorted(rows.items(), key=lambda kv: (kv[0].split(" ")[1], kv[0])))
    for prefix, title in PARTS:
        mine = {k: v for k, v in left.items() if k.split(" ")[1].startswith(prefix)}
        left = {k: v for k, v in left.items() if k not in mine}
        out += [f"## {title}", "", f"{len(mine)} routes.", "",
                "| Route | Needs | " + " | ".join(t for t, _, _ in ROLES.values()) + " |", "|---|---|" + "---|" * len(ROLES)]
        for key, row in mine.items():
            method, path = key.split(" ")
            shown = "/" + path[len(prefix):] if prefix else path
            out.append(f"| {method} `{shown}` | {row['needs'].replace('|', ' or ')} | "
                       + " | ".join(SIGN[row[r]] for r in ROLES) + " |")
        out.append("")
    return "\n".join(out)


def write(rows: dict[str, dict]) -> None:
    from tests.access_matrix.calls import SAVED

    SAVED.write_text("{\n" + ",\n".join(f" {json.dumps(k)}: {json.dumps(v)}" for k, v in sorted(rows.items())) + "\n}\n",
                     encoding="utf-8")
    PAGE.parent.mkdir(parents=True, exist_ok=True)
    PAGE.write_text(page(rows), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
         "tests/access_matrix/test_matrix.py::test_the_rows_are_what_the_product_answers"],
        cwd=ENGINE, env={**os.environ, "WRITE_ACCESS_MATRIX": "1"}, check=False).returncode)
