"""Check the finance template library in context/templates against the catalogue and a load.

Every template must parse, pass the same check a generated dashboard passes with nothing left
out, use a known category, and draw on the active load without an error. Empty figures are
listed as warnings: a filter that matches nothing on the sample ledger is worth a second look.

Usage: uv run python -m scripts.check_templates [--no-render]
"""

import sys
from pathlib import Path

import yaml

from app.dashboards import DashboardSpec, validate_spec
from app.domain import LIBRARY_FIELDS, TEMPLATE_CATEGORIES, registry_model
from app.platform.actor import acting_as, system_actor

FOLDER = Path("context/templates")


def main(render_too=True):
    model = registry_model()
    standard = set(model.dashboards)
    seen, problems, warnings, specs = set(), [], [], {}
    files = sorted(FOLDER.glob("*.yaml"))
    for path in files:
        raw = yaml.safe_load(path.read_text())
        name = path.name
        template_id = raw.get("id")
        if not template_id or template_id in seen or template_id in standard:
            problems.append(f"{name}: id {template_id!r} is missing or not unique")
        seen.add(template_id)
        for field in ("title", "description", "category", "audience"):
            if not raw.get(field):
                problems.append(f"{name}: {field} is missing")
        if raw.get("category") not in TEMPLATE_CATEGORIES:
            problems.append(f"{name}: category {raw.get('category')!r} is not one of "
                            f"{list(TEMPLATE_CATEGORIES)}")
        try:
            spec = DashboardSpec.model_validate(
                {k: v for k, v in raw.items() if k not in LIBRARY_FIELDS})
        except Exception as error:  # noqa: BLE001 - every parse failure is reported
            problems.append(f"{name}: {error}")
            continue
        try:
            _, notes = validate_spec(model, spec)
        except Exception as error:  # noqa: BLE001
            problems.append(f"{name}: {error}")
            continue
        problems += [f"{name}: {note}" for note in notes]
        specs[name] = spec
    if render_too and not problems:
        from app.dashboards import render
        from app.db import publication

        pub = publication()
        for name, spec in specs.items():
            try:
                drawn = render(pub, spec, {}, compare=False)
            except Exception as error:  # noqa: BLE001
                problems.append(f"{name}: does not draw: {error}")
                continue
            for section in drawn["sections"]:
                for tile in section["tiles"]:
                    if tile.get("value") is None:
                        warnings.append(f"{name}: tile {tile['label']} has no value")
                for chart in section["charts"]:
                    if chart.get("error"):
                        problems.append(f"{name}: chart {chart['title']}: {chart['error']}")
                    elif not chart["data"]["rows"]:
                        warnings.append(f"{name}: chart {chart['title']} has no rows")
    for line in warnings:
        print("warning:", line)
    for line in problems:
        print("PROBLEM:", line)
    print(f"{len(files)} templates, {len(problems)} problems, {len(warnings)} warnings")
    return 1 if problems else 0


if __name__ == "__main__":
    with acting_as(system_actor("system:schedule")):
        sys.exit(main(render_too="--no-render" not in sys.argv))
