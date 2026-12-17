#!/usr/bin/env python3
# This file is part of the fedlab_cu lab (not Fed-BioMed upstream).
# SPDX-License-Identifier: Apache-2.0

"""Hook invoked by ``step ca renew --exec <this> <crt> <key>``.

After a renew, Fed-BioMed must be told about the new files::

    fedbiomed <component> -p <FBM_PATH> certificate replace --force …

Then copy the public cert to ``pki/outbox/`` for OOB handover. When
``FEDLAB_CONTACT_RENEW=1``, skip mid-job RESTART_REQUIRED / node restart and
optionally push the public PEM to peers (``cert_push.py``). Otherwise nodes
run ``fedbiomed node restart`` and researcher writes ``pki/RESTART_REQUIRED``.

Required env: FEDLAB_ROLE, FBM_PATH.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


def _require_env(name: str) -> str:
    """Return env var or exit 2."""
    value = os.environ.get(name)
    if not value:
        print(f"renew_hook: missing env {name}", file=sys.stderr)
        sys.exit(2)
    return value


def _run(command: list[str]) -> None:
    """Run CLI; fail loudly on non-zero exit."""
    print("+", " ".join(command), flush=True)
    subprocess.run(command, check=True, text=True)


def main() -> int:
    """Replace cert in Fed-BioMed, export public cert, restart node if needed."""
    if len(sys.argv) < 3:
        print("usage: renew_hook.py <crt> <key>", file=sys.stderr)
        return 2

    certificate_path = Path(sys.argv[1])
    private_key_path = Path(sys.argv[2])
    role = _require_env("FEDLAB_ROLE")
    fbm_path = _require_env("FBM_PATH")
    print(f"renew_hook: role={role} crt={certificate_path}", flush=True)

    _run(
        [
            "fedbiomed",
            role,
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
    sync = Path("/opt/fedlab/scripts/00_oob/sync_tls_chain.py")
    if sync.is_file():
        _run([sys.executable, str(sync)])

    outbox = Path(fbm_path) / "pki" / "outbox"
    outbox.mkdir(parents=True, exist_ok=True)
    shutil.copy2(certificate_path, outbox / f"{role}.crt")

    contact = os.environ.get("FEDLAB_CONTACT_RENEW", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    if contact:
        push = Path("/opt/fedlab/scripts/10_contact_renew/cert_push.py")
        if push.is_file() and os.environ.get("PEER_CERT_URLS", "").strip():
            print("renew_hook: contact-renew — pushing public PEM to peers", flush=True)
            subprocess.run([sys.executable, str(push)], check=False, text=True)
        else:
            print(
                "renew_hook: contact-renew — replace done; no mid-job restart",
                flush=True,
            )
        return 0

    if role == "researcher":
        marker = Path(fbm_path) / "pki" / "RESTART_REQUIRED"
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        marker.write_text(f"restart required at {stamp}\n", encoding="utf-8")
        print("renew_hook: researcher cert replaced; manual container restart required")
        return 0

    _run(["fedbiomed", "node", "-p", fbm_path, "restart"])
    print("renew_hook: node restarted via CLI")
    return 0


if __name__ == "__main__":
    sys.exit(main())
