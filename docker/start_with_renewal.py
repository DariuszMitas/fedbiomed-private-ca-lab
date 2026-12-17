#!/usr/bin/env python3
# This file is part of the fedlab_cu lab (not Fed-BioMed upstream).
# SPDX-License-Identifier: Apache-2.0

"""Container CMD: optional renew_loop / cert ingest, then Fed-BioMed entrypoint.

Process chain (Fed-BioMed 6.5.1):

    tini (PID 1) --> this CMD --> /entrypoint-base.sh --> component

This lab does **not** start researcher gRPC here. Port 50051 is opened only when
you run training (``run_mnist.py`` / ``Experiment``). That avoids two processes
fighting for the same port.

Env (STEPPATH, CRT, KEY, HOOK, FEDLAB_ROLE) must already be set by Compose /
Dockerfile — no Python defaults.

Contact-renew path (default for this lab when FEDLAB_CONTACT_RENEW=1):
  - start HTTPS mTLS cert ingest on CERT_INGEST_PORT
  - do **not** start step renew --daemon (FEDLAB_DISABLE_RENEW_DAEMON implied)
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def _require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        print(
            f"start_with_renewal: missing env {name} "
            "(set in compose.yaml or Dockerfile ENV)",
            file=sys.stderr,
        )
        sys.exit(2)
    return value


def _truthy(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def main() -> int:
    _require_env("FEDLAB_ROLE")
    for name in ("STEPPATH", "CRT", "KEY", "HOOK"):
        _require_env(name)

    contact = _truthy("FEDLAB_CONTACT_RENEW")
    disable_daemon = contact or _truthy("FEDLAB_DISABLE_RENEW_DAEMON")

    if contact:
        ingest = "/opt/fedlab/scripts/10_contact_renew/cert_ingest_server.py"
        print("start_with_renewal: starting cert ingest (HTTPS mTLS)", flush=True)
        subprocess.Popen(
            [sys.executable, ingest],
            start_new_session=True,
        )

    if disable_daemon:
        print(
            "start_with_renewal: renew daemon disabled "
            "(FEDLAB_CONTACT_RENEW / FEDLAB_DISABLE_RENEW_DAEMON)",
            flush=True,
        )
    else:
        # Background renew only (waits until CRT/KEY exist). No gRPC here.
        subprocess.Popen(
            [sys.executable, "/opt/fedlab/scripts/20_background/renew_loop.py"],
            start_new_session=True,
        )

    entrypoint = Path("/entrypoint-base.sh")
    if not entrypoint.is_file():
        print("start_with_renewal: /entrypoint-base.sh missing", file=sys.stderr)
        return 1

    os.execv("/bin/bash", ["bash", str(entrypoint), *sys.argv[1:]])
    return 1


if __name__ == "__main__":
    sys.exit(main())
