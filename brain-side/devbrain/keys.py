"""devbrain's signing key pair: made on first start, kept in the key folder, never committed.

`private.pem` (mode 0600) signs person and service tokens; `public.pem` is what the engine trusts
(`BRAIN_TOKEN_PUBLIC_KEY_FILE`). Run `python -m devbrain.keys [folder]` to make them ahead of a start; it prints
where the public key is, never a key.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from data_proxy.token import TokenSigner, generate_private_key, private_pem, public_pem

PRIVATE_NAME = "private.pem"
PUBLIC_NAME = "public.pem"


def ensure_keys(folder: Path) -> TokenSigner:
    folder.mkdir(parents=True, exist_ok=True)
    private_path, public_path = folder / PRIVATE_NAME, folder / PUBLIC_NAME
    if private_path.exists():
        signer = TokenSigner.from_file(private_path)
    else:
        key = generate_private_key()
        fd = os.open(private_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(private_pem(key))
        signer = TokenSigner(key)
    if not public_path.exists() or public_path.read_bytes() != signer.public_pem():
        public_path.write_bytes(public_pem(signer.public_key))
        public_path.chmod(0o644)
    return signer


def main(argv: list[str]) -> int:
    from .settings import default_key_dir

    folder = Path(argv[1]) if len(argv) > 1 else default_key_dir()
    signer = ensure_keys(folder)
    print(f"public key: {folder / PUBLIC_NAME} (kid {signer.kid})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
