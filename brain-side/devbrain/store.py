"""devbrain's local storage (SQLite): sessions, tasks, facts, project members added, and the notification log.

Delivery ends here: a notification is a row in `notifications`, never an email or a message.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY, kind TEXT NOT NULL, person_id TEXT NOT NULL, expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY, idempotency_key TEXT UNIQUE, request TEXT NOT NULL, body TEXT NOT NULL,
    link_id TEXT, seq INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS tasks_link ON tasks(link_id);
CREATE TABLE IF NOT EXISTS facts (
    fact_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, kind TEXT NOT NULL, load_id TEXT NOT NULL, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS members_added (
    project_id TEXT NOT NULL, person_id TEXT NOT NULL, PRIMARY KEY (project_id, person_id)
);
CREATE TABLE IF NOT EXISTS notifications (
    id TEXT PRIMARY KEY, type TEXT NOT NULL, at TEXT NOT NULL, recipients TEXT NOT NULL, object TEXT NOT NULL,
    text TEXT NOT NULL, link TEXT NOT NULL, channels TEXT NOT NULL, bundle INTEGER NOT NULL,
    received_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
"""


class Store:
    def __init__(self, path: str | Path = ":memory:") -> None:
        self._db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._db.executescript(SCHEMA)

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise

    def rows(self, sql: str, params: tuple | list = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._db.execute(sql, params))

    def row(self, sql: str, params: tuple | list = ()) -> sqlite3.Row | None:
        found = self.rows(sql, params)
        return found[0] if found else None

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # -- notifications, for the development log -------------------------------------------------------------
    def notifications_for(self, person_id: str) -> list[dict[str, Any]]:
        out = []
        for r in self.rows("SELECT * FROM notifications ORDER BY received_at DESC, id"):
            recipients = json.loads(r["recipients"])
            if person_id in recipients:
                out.append({"id": r["id"], "type": r["type"], "at": r["at"], "object": json.loads(r["object"]),
                            "text": r["text"], "link": r["link"], "channels": json.loads(r["channels"]),
                            "bundle": bool(r["bundle"]), "received_at": r["received_at"]})
        return out
