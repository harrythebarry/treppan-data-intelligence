"""Each module lists its own routes for tests/access/test_every_route.py, in routes/<module>.py:

    D = "/api/data/v1"
    ROUTES = {("GET", D + "/boards/{board_id}"): {},                  # called as a person with no level
              ("POST", D + "/boards"): {"json": {...}},               # or {"refused": True}: must be 403 or 404
              ("DELETE", D + "/boards/{board_id}"): "nothing"}        # or the reason it can hold no figure
    SHOWS = [("GET", D + "/boards/{board_id}")]                       # must show the CFO a figure
    def store(conn, owner, planted, publication_id) -> dict: ...      # plant a figure in one of each object, owned by
                                                                      # `owner`; answer the ids the paths need

`store` is needed by any module that keeps figures, and by any path with an id. A reason is for a route that cannot
answer with a figure, not for one that should not.
"""

from __future__ import annotations

import importlib
import pkgutil

MODULES = [importlib.import_module(f"{__name__}.{info.name}") for info in pkgutil.iter_modules(__path__)]
