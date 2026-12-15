"""The follow-up runs in the worker's own process: in the test process the API has already loaded every module, which
would hide a worker that never registers it."""

import os
import subprocess
import sys
import time
from pathlib import Path

from app.db import one
from tests.conftest import SOURCES
from tests.test_lenses import drain, tuned  # noqa: F401


def test_a_worker_process_follows_a_load_on_its_own(client, loads, tuned, tmp_path):  # noqa: F811
    client.post(f"/api/v1/loads/{loads[0]['id']}/activate", headers=SOURCES)
    drain()
    assert one("SELECT count(*) AS n FROM di.lens_signals")["n"] == 0
    log = (tmp_path / "worker.log").open("w")
    worker = subprocess.Popen([sys.executable, "-m", "app.worker"], cwd=Path(__file__).parents[2], stdout=log, stderr=log,
                              env={**os.environ, "BRAIN_INTEGRATION_URL": "", "BRAIN_SERVICE_TOKEN": ""})
    try:
        for _ in range(120):
            job = one("SELECT status FROM ops.jobs WHERE kind='lens_follow'")
            if job and job["status"] in ("succeeded", "failed"):
                break
            time.sleep(0.5)
    finally:
        worker.terminate()
        worker.wait(timeout=20)
        log.close()
    assert job and job["status"] == "succeeded", (tmp_path / "worker.log").read_text()[-2000:]
    assert one("SELECT count(*) AS n FROM di.lens_signals WHERE lens_id='collections_watch'")["n"] > 0
    assert one("SELECT finished_at FROM di.lens_loads")["finished_at"]
