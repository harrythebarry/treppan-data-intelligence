"""Explicit local workspace reset. Preserves loads, controls, Watch and the published model.

Clears what people made, for every local persona: conversations, reports, dashboards built
from a prompt, pins, tasks, rooms, briefs, insights, exports and the job history.
Stop the worker first, then run: uv run python scripts/reset_workspace.py --yes
"""

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import text

from app.config import settings
from app.db import engine

TABLES = (
    "app.room_messages", "app.task_events", "app.tasks", "app.room_members", "app.rooms",
    "app.pins", "app.dashboard_revisions", "app.dashboards", "app.exports",
    "app.report_revisions", "app.reports", "app.messages", "app.conversations", "app.briefs",
    "app.insights", "ops.queries", "ops.job_events", "ops.jobs",
)


def reset():
    with engine("admin").begin() as conn:
        for table in TABLES:
            count = conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one()
            print(f"{table}: clearing {count}")
        conn.execute(text(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY CASCADE"))
        conn.execute(text("UPDATE ops.watch_items SET status='open'"))
        conn.execute(text("UPDATE ops.workspace_state SET epoch=gen_random_uuid() WHERE singleton"))
    root = settings().export_dir.resolve()
    count = 0
    if root.exists():
        for item in root.iterdir():
            if item.name.startswith("."):
                continue
            files = [item] if item.is_file() else list(item.rglob("*"))
            count += sum(1 for f in files if f.suffix in (".pdf", ".xlsx", ".html"))
            if item.is_dir() and not item.is_symlink():
                shutil.rmtree(item)
            else:
                item.unlink()
    print(f"Generated export files removed: {count}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Confirm deletion of every saved conversation, dashboard, pin, task, room and export",
    )
    args = parser.parse_args()
    if not args.yes:
        parser.error("Explicit --yes is required. Stop the worker before resetting.")
    reset()
