"""Temporary authenticated HTTPS links to the running local Docker application.

No secrets are committed. `start` writes access details to ignored storage/preview.
Quick-tunnel hostnames are temporary; they cannot be chosen as custom domains.
"""

import argparse
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "storage" / "preview"
APPS = [
    ("Syncra_OS", 5180, "frontend:80"),
    ("Syncra_OS_b", 5181, "syncra-os-aurora-frontend:80"),
    ("Backend", 8180, "api:8000"),
]


def command(*args):
    return subprocess.run(args, cwd=ROOT, check=True, capture_output=True, text=True)


def stop():
    path = STATE / "tunnels.json"
    if path.exists():
        for item in json.loads(path.read_text()):
            try:
                process = subprocess.run(
                    ["ps", "-p", str(item["pid"]), "-o", "command="], capture_output=True, text=True
                ).stdout
                if "cloudflared" in process and f"127.0.0.1:{item['port']}" in process:
                    os.kill(item["pid"], signal.SIGTERM)
            except ProcessLookupError:
                pass
        path.unlink()
    subprocess.run(["docker", "rm", "-f", "syncra-preview-gateway"], capture_output=True)
    print("Temporary preview links stopped.")


def start():
    STATE.mkdir(parents=True, exist_ok=True)
    if (STATE / "tunnels.json").exists():
        raise SystemExit("Preview already registered. Use status or stop before starting again.")
    access_path = STATE / "access.json"
    access = (
        json.loads(access_path.read_text())
        if access_path.exists()
        else {"username": "syncra", "password": secrets.token_urlsafe(18)}
    )
    access_path.write_text(json.dumps(access, indent=2))
    access_path.chmod(0o600)
    hashed = subprocess.run(
        ["openssl", "passwd", "-apr1", "-stdin"],
        input=access["password"] + "\n",
        text=True,
        capture_output=True,
        check=True,
    ).stdout.strip()
    (STATE / "htpasswd").write_text(access["username"] + ":" + hashed + "\n")
    servers = []
    for name, port, upstream in APPS:
        servers.append(f'''server {{
    listen {port};
    server_name _;
    auth_basic "{name} preview";
    auth_basic_user_file /etc/nginx/preview/htpasswd;
    client_max_body_size 128k;
    resolver 127.0.0.11 valid=5s ipv6=off;
    location / {{
        set $upstream {upstream};
        proxy_pass http://$upstream;
        proxy_set_header Host {"api" if name == "Backend" else "localhost"};
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_http_version 1.1;
        proxy_buffering off;
        proxy_read_timeout 90s;
    }}
    add_header X-Content-Type-Options nosniff always;
    add_header Referrer-Policy no-referrer always;
    add_header X-Robots-Tag "noindex, nofollow" always;
}}''')
    (STATE / "gateway.conf").write_text("\n".join(servers))
    command(
        "docker",
        "run",
        "-d",
        "--name",
        "syncra-preview-gateway",
        "--restart",
        "unless-stopped",
        "--network",
        "syncra-os_default",
        "-p",
        "127.0.0.1:5180:5180",
        "-p",
        "127.0.0.1:5181:5181",
        "-p",
        "127.0.0.1:8180:8180",
        "-v",
        f"{STATE}/gateway.conf:/etc/nginx/conf.d/default.conf:ro",
        "-v",
        f"{STATE}/htpasswd:/etc/nginx/preview/htpasswd:ro",
        "nginx:stable-alpine",
    )
    tunnels = []
    try:
        for name, port, _ in APPS:
            log_path = STATE / (name + ".log")
            with log_path.open("w") as log:
                process = subprocess.Popen(
                    [
                        "cloudflared",
                        "tunnel",
                        "--no-autoupdate",
                        "--url",
                        f"http://127.0.0.1:{port}",
                    ],
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=log,
                    start_new_session=True,
                )
            tunnels.append({"name": name, "pid": process.pid, "port": port, "url": None})
        (STATE / "tunnels.json").write_text(json.dumps(tunnels, indent=2))
        if shutil.which("caffeinate"):
            subprocess.Popen(
                ["caffeinate", "-i", "-w", str(tunnels[0]["pid"])],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            for item in tunnels:
                log = (STATE / (item["name"] + ".log")).read_text()
                matches = re.findall(r"https://[a-z0-9-]+\.trycloudflare\.com", log)
                if matches:
                    item["url"] = matches[0]
            if all(item["url"] for item in tunnels):
                break
            time.sleep(1)
        if not all(item["url"] for item in tunnels):
            raise RuntimeError("Tunnel creation incomplete; inspect ignored storage/preview logs.")
        (STATE / "tunnels.json").write_text(json.dumps(tunnels, indent=2))
        # Preserve the local-only allowlist; add only the actual preview origins.
        env_path = ROOT / ".env"
        lines = env_path.read_text().splitlines()
        index = next(i for i, line in enumerate(lines) if line.startswith("CORS_ORIGINS="))
        origins = json.loads(lines[index].split("=", 1)[1].strip("'"))
        origins = [value for value in origins if not value.endswith(".trycloudflare.com")]
        origins += [item["url"] for item in tunnels]
        lines[index] = "CORS_ORIGINS=" + json.dumps(origins, separators=(",", ":"))
        env_path.write_text("\n".join(lines) + "\n")
        command("docker", "compose", "up", "-d", "--no-deps", "api", "worker")
        print(json.dumps({item["name"]: item["url"] for item in tunnels}, indent=2))
        print("Login details: storage/preview/access.json (ignored by Git)")
    except Exception:
        stop()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "status", "stop"])
    args = parser.parse_args()
    if args.action == "start":
        start()
    elif args.action == "stop":
        stop()
    else:
        path = STATE / "tunnels.json"
        print(path.read_text() if path.exists() else "Preview is stopped.")


if __name__ == "__main__":
    main()
