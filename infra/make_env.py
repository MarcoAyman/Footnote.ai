"""Create or top up the repo-root .env. Appends only missing keys, never prints values."""

import base64
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
ENV = ROOT / ".env"

DEFAULTS = {
    "POSTGRES_USER": lambda: "footnote",
    "POSTGRES_DB": lambda: "footnote",
    "POSTGRES_PASSWORD": lambda: secrets.token_urlsafe(32),
    "FOOTNOTE_MASTER_KEY": lambda: base64.b64encode(secrets.token_bytes(32)).decode(),
}


def main() -> None:
    text = ENV.read_text() if ENV.exists() else ""
    present = {
        ln.split("=", 1)[0].strip()
        for ln in text.splitlines()
        if "=" in ln and not ln.lstrip().startswith("#")
    }
    missing = [k for k in DEFAULTS if k not in present]
    if missing:
        add = "".join(f"{k}={DEFAULTS[k]()}\n" for k in missing)
        if text and not text.endswith("\n"):
            add = "\n" + add
        fd = os.open(ENV, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a") as fh:
            fh.write(add)
    os.chmod(ENV, 0o600)
    print("added: " + (", ".join(missing) if missing else "nothing (all keys present)"))


if __name__ == "__main__":
    main()
