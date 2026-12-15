"""The admin module's routes for tests/access/test_every_route.py. None answers with a ledger figure:
they hold names, states, ids, counts of rows and the words people gave as reasons."""

D = "/api/data/v1"
ROUTES = {
    ("GET", D + "/deleted"): "names of deleted objects, who and when",
    ("POST", D + "/deleted/{type}/{object_id}:restore"): "a type and an id",
    ("GET", D + "/audit"): "who did what and why; no figure is written to it",
    ("GET", D + "/admin/kpis"): "definitions, owners and sign-off states",
    ("POST", D + "/admin/kpis/{kpi_id}:certify"): "a sign-off state",
    ("GET", D + "/admin/loads"): "load dates and row counts",
    ("GET", D + "/admin/loads/{load_id}/controls"): "pass or fail; the amounts are not listed",
    ("POST", D + "/admin/loads/{load_id}:activate"): "a load id",
    ("GET", D + "/admin/schedule"): "connection names and times",
    ("PUT", D + "/admin/schedule/{connection_id}"): "a schedule",
    ("GET", D + "/admin/source-changes"): "what changed in a source, in words",
    ("POST", D + "/admin/source-changes/{item_id}:explain"): "a status",
    ("GET", D + "/admin/mappings/suggestions"): "Brain names and business names",
}
SHOWS = []
