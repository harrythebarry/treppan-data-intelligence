"""The checks that people and CI run by hand start, read the figures and pass: a script has no signed-in person."""

import subprocess
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("script", ["verify_data", "check_templates"])
def test_the_script_runs_on_its_own_and_finds_nothing_wrong(script, database):
    ran = subprocess.run([sys.executable, "-m", f"scripts.{script}"], cwd=ENGINE, capture_output=True, text=True,
                         timeout=300, stdin=subprocess.DEVNULL)
    assert ran.returncode == 0, ran.stdout[-2000:] + ran.stderr[-2000:]
