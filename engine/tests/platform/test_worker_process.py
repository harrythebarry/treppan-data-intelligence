"""The worker is its own process. These tests start one, because in the test process the API has already loaded the
modules and hides a worker that does not."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[2]


def run(code: str) -> str:
    done = subprocess.run([sys.executable, "-c", code], cwd=ENGINE, capture_output=True, text=True, timeout=60,
                          env={**os.environ, "BRAIN_INTEGRATION_URL": "http://brain.test/internal/data/v1",
                               "BRAIN_SERVICE_TOKEN": "test-only"})
    assert done.returncode == 0, done.stderr[-2000:]
    return done.stdout.strip()


def test_a_worker_process_has_the_same_access_rules_as_the_api():
    out = run("import app.worker as w\nfrom app.platform import people\nw.prepare()\n"
              "print(people._hooks['actor'].__module__, people._hooks['people'] is not None)")
    assert out == "app.modules.access.service True"


def test_every_module_the_api_mounts_is_loaded_in_the_worker():
    out = run("import sys\nimport app.worker as w\nfrom app.modules import module_names\nw.prepare()\n"
              "print(all(f'app.modules.{n}.router' in sys.modules for n in module_names()), len(module_names()) > 0)")
    assert out == "True True"
