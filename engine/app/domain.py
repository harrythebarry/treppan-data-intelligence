"""The published business model: views, columns, dimensions, measures and dashboard templates.

The registry files are the readable source. Publishing stores the normalised model with its
semantic version, and every query reads the model of the publication it is pinned to.
"""

from functools import lru_cache

import yaml

from app.config import settings
from app.db import one

UNIT_OF_ROLE = {"flow": "AED", "balance": "AED", "series": "AED", "days": "days",
                "local": "entity currency"}
NUMERIC_ROLES = {"flow", "balance", "series", "days", "count", "local"}
MEASURE_ROLES = {"flow", "balance", "series", "local"}

# The finance template library: ready dashboards to start from, apart from the nine standard
# views. Each template is a dashboard specification plus these fields for the library.
TEMPLATE_CATEGORIES = {
    "executive": "Executive and board",
    "cash": "Cash and treasury",
    "receivables": "Receivables and collections",
    "sales": "Sales and customers",
    "payables": "Payables and vendors",
    "performance": "Profit and performance",
    "projects": "Projects and development",
    "tax": "VAT and tax",
    "close": "Close and controls",
    "business": "Business units",
}
LIBRARY_FIELDS = ("category", "audience", "tags")


class Model:
    def __init__(self, data):
        self.data = data
        self.views = {v["name"]: v for v in data["views"]}
        self.dimensions = data["dimensions"]
        self.measures = {m["id"]: m for m in data["measures"]}
        self.dashboards = {d["id"]: d for d in data.get("dashboards", [])}
        self.templates = {t["id"]: t for t in data.get("templates", [])}
        self.rules = data["rules"]
        self.examples = data.get("examples", [])
        self.hierarchies = data.get("hierarchies", [])
        self.lenses = {lens["id"]: lens for lens in data.get("lenses", [])}

    def columns(self, view):
        return self.views[view]["columns"]

    def dimension_column(self, view, dimension):
        """The column that carries a dimension in a view, or None if the view has none."""
        columns = self.columns(view)
        preferred = self.dimensions.get(dimension, {}).get("column", dimension)
        if preferred in columns:
            return preferred
        return dimension if dimension in columns else None

    def measure_dimensions(self, measure_id):
        view = self.measures[measure_id]["view"]
        return [d for d in self.dimensions if self.dimension_column(view, d)]

    def measure_unit(self, measure_id):
        return self.measures[measure_id].get("unit", "AED")

    def starting_spec(self, template_id):
        """A standard view's or a library template's specification, without library fields;
        None when the id is neither."""
        raw = self.dashboards.get(template_id) or self.templates.get(template_id)
        return None if raw is None else {k: v for k, v in raw.items()
                                         if k not in LIBRARY_FIELDS}


def normalise(registry, dashboards, templates=(), lenses=()):
    views = []
    for view in registry["views"]:
        columns = {}
        for name, (role, label) in view["columns"].items():
            columns[name] = {"role": role, "label": label, "unit": UNIT_OF_ROLE.get(role),
                             "numeric": role in NUMERIC_ROLES}
        views.append(dict(view, columns=columns))
    return {
        "version": registry["version"], "review_basis": registry["review_basis"],
        "rules": registry["rules"], "views": views, "dimensions": registry["dimensions"],
        "hierarchies": registry.get("hierarchies", []),
        "measures": registry["measures"], "examples": registry.get("examples", []),
        "dashboards": dashboards, "templates": list(templates), "lenses": list(lenses),
    }


def registry_model():
    """Read the model from the registry files. Used when publishing and in validation."""
    cfg = settings()
    registry = yaml.safe_load(cfg.context_registry.read_text())
    folder = cfg.context_registry.parent / "dashboards"
    dashboards = [yaml.safe_load(p.read_text()) for p in sorted(folder.glob("*.yaml"))]
    dashboards.sort(key=lambda d: d.get("order", 99))
    return Model(normalise(registry, dashboards, library_templates(), lens_definitions()))


def library_files():
    return sorted((settings().context_registry.parent / "templates").glob("*.yaml"))


def lens_files():
    """The data lens definitions (docs/DATA_LENSES.md), one lens per file."""
    return sorted((settings().context_registry.parent / "lenses").glob("*.yaml"))


def lens_definitions():
    return [yaml.safe_load(p.read_text()) for p in lens_files()]


def library_templates():
    return [yaml.safe_load(p.read_text()) for p in library_files()]


@lru_cache(maxsize=8)
def model_for(semantic_version):
    row = one("SELECT model FROM semantic.models WHERE semantic_version=:v",
              {"v": semantic_version})
    if not row:
        raise LookupError("No published model for this semantic version.")
    return Model(row["model"])


def current_model(pub=None):
    if pub is None:
        from app.db import publication

        pub = publication()
    return model_for(pub["semantic_version"])
