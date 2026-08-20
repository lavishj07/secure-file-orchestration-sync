#!/usr/bin/env python3
"""One-command local development bootstrap (certificates, env, directories)."""

from __future__ import annotations

import base64
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    os.chdir(ROOT)
    (ROOT / "data").mkdir(exist_ok=True)
    (ROOT / "logs").mkdir(exist_ok=True)
    (ROOT / "certs").mkdir(exist_ok=True)
    env_path = ROOT / ".env"
    if not env_path.exists():
        key = base64.b64encode(os.urandom(32)).decode()
        sample = (ROOT / ".env.example").read_text()
        env_path.write_text(sample.replace("ENCRYPTION_KEY=\n", f"ENCRYPTION_KEY={key}\n"))
        print("Wrote .env with a generated ENCRYPTION_KEY")
    if not (ROOT / "certs" / "dev-cert.pem").exists():
        subprocess.check_call([sys.executable, "scripts/generate_certificate.py"])
    print("Development setup complete.")
    print("Demo accounts (development only): admin / AdminDemo!234  and  demo / UserDemo!2345")
    print("Start server: python -m server")
    print("Start client: python -m client")


if __name__ == "__main__":
    main()
