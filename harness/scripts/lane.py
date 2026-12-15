"""A private local stack for one agent: its own database, ports and Brain stand-in, with no model keys.

    engine/.venv/bin/python harness/scripts/lane.py create  <agent>    copy tdi_dev to tdi_dev_<agent>, then run
                                                                        every newer migration there
    engine/.venv/bin/python harness/scripts/lane.py engine|worker|devbrain|web <agent>    run it in the foreground
    engine/.venv/bin/python harness/scripts/lane.py drop    <agent>    drop the copy
    engine/.venv/bin/python harness/scripts/lane.py ports   <agent>

Run `create` again whenever your migration changes: it drops your copy and makes a fresh one (about a minute).
Only databases called tdi_dev_<agent> are ever created, changed or dropped here. Passwords are never printed.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

import _lib as lib

# agent: (lane number, its migration, the one before it)
LANES = {"databoards": (1, "016", "015"), "data-lens": (2, "017", "016"), "datarooms": (3, "018", "017"),
         "evidence": (4, "019", "018"), "ask-mcp": (5, "020", "019"), "admin-sources": (6, "021", "020"),
         "access-proof": (7, None, None), "e2e": (8, None, None), "finance-port": (9, None, None),
         # "e2e" is the copy people look at; "acceptance" is the e2e agent's own.
         "handover": (10, None, None), "acceptance": (11, None, None)}
# The last migration whose real content tdi_dev holds (it was stamped ahead). Raise it when a gate applies more.
APPLIED = "023"
BIN = "/opt/homebrew/bin"
# The server is Postgres.app 17; Homebrew's pg_dump is older and refuses it.
PG = "/Applications/Postgres.app/Contents/Versions/17/bin"
URLS = ("DATABASE_ADMIN_URL", "DATABASE_URL", "ANALYTICS_DATABASE_URL")
# Set to nothing so that no lane can reach a paid model by accident.
NO_MODEL = ("ANTHROPIC_API_KEY", "MODEL_API_KEY", "AZURE_OPENAI_API_KEY", "AZURE_OPENAI_ENDPOINT", "MODEL_BASE_URL",
            "MODEL_EMBEDDING_API_KEY", "MODEL_EMBEDDING_BASE_URL")


def settings_file() -> dict[str, str]:
    rows = (lib.ROOT / "engine" / ".env").read_text().splitlines()
    return dict(r.split("=", 1) for r in rows if "=" in r and not r.startswith("#"))


def ports(agent: str) -> dict[str, int]:
    n = LANES[agent][0]
    return {"engine": 8040 + n, "devbrain": 8060 + n, "web": 5200 + n}


def environment(agent: str) -> dict[str, str]:
    at, name = ports(agent), database(agent)
    private = lib.ROOT / "brain-side" / "devbrain" / ".local" / agent
    env = {**os.environ, "PATH": BIN + ":" + os.environ["PATH"], "APP_ENV": "local", "AUTH_MODE": "brain",
           "BRAIN_TOKEN_PUBLIC_KEY_FILE": str(private / "public.pem"), "BRAIN_SERVICE_TOKEN": "tdi-lane-only",
           "BRAIN_INTEGRATION_URL": f"http://127.0.0.1:{at['devbrain']}/internal/data/v1",
           "DEVBRAIN_PORT": str(at["devbrain"]), "DEVBRAIN_KEY_DIR": str(private),
           "DEVBRAIN_DB": str(private / "devbrain.sqlite"),
           "DEVBRAIN_ENGINE_URL": f"http://127.0.0.1:{at['engine']}",
           "VITE_PROXY_TARGET": f"http://127.0.0.1:{at['devbrain']}",
           "CORS_ORIGINS": f'["http://localhost:{at["web"]}"]'}
    private.mkdir(parents=True, exist_ok=True)
    values = settings_file()
    for key in URLS:
        env[key] = re.sub(r"/[^/?]+(\?|$)", rf"/{name}\1", values[key].strip().strip('"'))
    return env | {key: "" for key in NO_MODEL}


def database(agent: str) -> str:
    return "tdi_dev_" + agent.replace("-", "_")


def run(command: list[str], folder: str, env: dict[str, str]) -> None:
    sys.exit(subprocess.run(command, cwd=lib.ROOT / folder, env=env).returncode)


def main() -> None:
    if len(sys.argv) != 3 or sys.argv[2] not in LANES:
        raise SystemExit(__doc__ + "\nAgents: " + ", ".join(LANES))
    what, agent = sys.argv[1:]
    at, env, name = ports(agent), environment(agent), database(agent)
    _, mine, before = LANES[agent]
    if what == "ports":
        print(" ".join(f"{k}={v}" for k, v in at.items()), f"database={name}")
    elif what == "create":
        subprocess.run([f"{PG}/dropdb", "--if-exists", name], check=True)
        subprocess.run([f"{PG}/createdb", name], check=True)
        dump = subprocess.Popen([f"{PG}/pg_dump", "-Fc", "tdi_dev"], stdout=subprocess.PIPE)
        subprocess.run([f"{PG}/pg_restore", "-d", name, "--exit-on-error"], stdin=dump.stdout, check=True)
        if dump.wait():
            raise SystemExit("pg_dump failed")
        alembic = lambda *step: subprocess.run(["uv", "run", "alembic", *step], cwd=lib.ROOT / "engine",  # noqa: E731
                                               env=env).returncode
        # The modules read each other's tables, so run every migration tdi_dev does not have yet. If another agent's
        # unfinished one breaks, run yours alone and say so.
        if alembic("stamp", APPLIED) or alembic("upgrade", "head"):
            print("Another migration failed: running yours alone. Screens that read the others' tables will not work.")
            if mine and (alembic("stamp", before) or alembic("upgrade", mine)):
                raise SystemExit("your migration failed")
        # A restored copy has no planner statistics: without them the first figures run into the time limit.
        subprocess.run([f"{PG}/vacuumdb", "--analyze-only", "--quiet", name], check=True)
        print(f"{name} is ready")
    elif what == "drop":
        run([f"{PG}/dropdb", "--if-exists", name], ".", env)
    elif what == "engine":
        run(["uv", "run", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(at["engine"])], "engine", env)
    elif what == "worker":
        run(["uv", "run", "python", "-m", "app.worker"], "engine", env)
    elif what == "devbrain":
        run(["uv", "run", "python", "-m", "devbrain"], "brain-side", env)
    elif what == "web":
        run(["npx", "vite", "--port", str(at["web"]), "--strictPort"], "web", env)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
