#!/usr/bin/env python3
# This file is part of the fedlab_cu lab (not Fed-BioMed upstream).
# SPDX-License-Identifier: Apache-2.0

"""Enroll a Fed-BioMed component with step-ca and install the leaf certificate.

Run inside a researcher or node container after the CA issued a one-time token::

    docker exec -e COMPONENT_NAME=… -e TOKEN_FILE=… -e FINGERPRINT=… \\
        fedlab_cu-hospital-a python3 /opt/fedlab/scripts/00_oob/enroll.py

Required env (Compose / Dockerfile / docker exec -e): COMPONENT_NAME, CA_URL,
FINGERPRINT, TOKEN_FILE, CRT, KEY, FBM_COMPONENT, FBM_PATH, STEPPATH.

Happy path: bootstrap (once) → ``step ca certificate`` → ``certificate replace --force``.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def _require_env(name: str) -> str:
    """Return env var or exit 2."""
    value = os.environ.get(name)
    if not value:
        print(f"enroll: missing env {name}", file=sys.stderr)
        sys.exit(2)
    return value


def _run(command: list[str]) -> None:
    """Run CLI; fail loudly on non-zero exit."""
    print("+", " ".join(command), flush=True)
    subprocess.run(command, check=True, text=True)


def main() -> int:
    """Bootstrap CA trust, request leaf cert, install into Fed-BioMed."""
    component_name = _require_env("COMPONENT_NAME")
    ca_url = _require_env("CA_URL")
    fingerprint = _require_env("FINGERPRINT")
    token_file = Path(_require_env("TOKEN_FILE"))
    certificate_path = Path(_require_env("CRT"))
    private_key_path = Path(_require_env("KEY"))
    fbm_component = _require_env("FBM_COMPONENT")
    fbm_path = _require_env("FBM_PATH")
    step_path = Path(_require_env("STEPPATH"))

    certificate_path.parent.mkdir(parents=True, exist_ok=True)
    private_key_path.parent.mkdir(parents=True, exist_ok=True)
    step_path.mkdir(parents=True, exist_ok=True)

    defaults = step_path / "config" / "defaults.json"
    if not defaults.is_file():
        _run(
            [
                "step",
                "ca",
                "bootstrap",
                "--ca-url",
                ca_url,
                "--fingerprint",
                fingerprint,
                "--force",
            ]
        )

    token = token_file.read_text(encoding="utf-8").strip()
    _run(
        [
            "step",
            "ca",
            "certificate",
            component_name,
            str(certificate_path),
            str(private_key_path),
            "--token",
            token,
            "--force",
        ]
    )

    _run(
        [
            "fedbiomed",
            fbm_component,
            "-p",
            fbm_path,
            "certificate",
            "replace",
            "--public-key",
            str(certificate_path),
            "--private-key",
            str(private_key_path),
            "--force",
        ]
    )

    # replace often keeps only the leaf in etc/certs; gRPC needs Intermediate too
    sync = Path(__file__).resolve().parent / "sync_tls_chain.py"
    if sync.is_file():
        _run([sys.executable, str(sync)])
    else:
        print(
            "enroll: sync_tls_chain.py missing in image — "
            "host runner should call sync_fbm_tls_chain",
            flush=True,
        )

    print(
        f"enroll: installed certificate for {component_name} into {fbm_component}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
