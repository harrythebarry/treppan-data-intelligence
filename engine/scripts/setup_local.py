"""Create local-only configuration. `make sample` writes the sample ledger to data/input."""

import base64
import os
import re
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for directory in ("data/input", "storage/exports", "artifacts/test-results"):
    (ROOT / directory).mkdir(parents=True, exist_ok=True)
env = ROOT / ".env"
if not env.exists():
    values = (ROOT / ".env.example").read_text()
    passwords = {
        name: secrets.token_hex(20)
        for name in ("POSTGRES_PASSWORD", "APP_DB_PASSWORD", "READER_DB_PASSWORD")
    }
    for name, password in passwords.items():
        values = values.replace(f"{name}=replace-me", f"{name}={password}")
    values = values.replace("postgres:replace-me@", f"postgres:{passwords['POSTGRES_PASSWORD']}@")
    values = values.replace("syncra_app:replace-me@", f"syncra_app:{passwords['APP_DB_PASSWORD']}@")
    values = values.replace(
        "syncra_reader:replace-me@", f"syncra_reader:{passwords['READER_DB_PASSWORD']}@"
    )
    env.write_text(values)
    env.chmod(0o600)
values = env.read_text()
# A Fernet key (32 random bytes, URL-safe base64) for the integration portal's secrets.
if not re.search(r"^INTEGRATION_SECRET_KEY=.+$", values, flags=re.MULTILINE):
    key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
    if re.search(r"^INTEGRATION_SECRET_KEY=$", values, flags=re.MULTILINE):
        values = re.sub(r"^INTEGRATION_SECRET_KEY=$", f"INTEGRATION_SECRET_KEY={key}", values,
                        flags=re.MULTILINE)
    else:
        values += f"\nINTEGRATION_SECRET_KEY={key}\n"
for key, value in [("LOCAL_UID", os.getuid()), ("LOCAL_GID", os.getgid())]:
    if key + "=" not in values:
        values += f"\n{key}={value}\n"
    else:
        values = re.sub(r"^" + key + r"=.*$", f"{key}={value}", values, flags=re.MULTILINE)
env.write_text(values)
env.chmod(0o600)
print("Local configuration prepared. Existing model settings preserved; no key values printed.")
