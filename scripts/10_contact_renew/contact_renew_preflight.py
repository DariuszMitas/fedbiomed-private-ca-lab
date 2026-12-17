#!/usr/bin/env python3
# This file is part of the fedlab_cu lab (not Fed-BioMed upstream).
# SPDX-License-Identifier: Apache-2.0

"""Contact-time renew: if leaf age >= T/2, renew+replace and push public PEM.

Policy (lab): renew when ``now >= notBefore + (notAfter-notBefore)/2``.
Uses ``step ca renew`` (no new token), ``certificate replace``, then
``cert_push.py`` to peers over HTTPS mTLS.

Required env: CRT, KEY, STEPPATH, FEDLAB_ROLE, FBM_PATH, FBM_COMPONENT.
Optional: FEDLAB_SKIP_CONTACT_RENEW=1 (no-op exit 0),
FEDLAB_CONTACT_RENEW_FORCE=1 (renew even before T/2),
FEDLAB_NODE_RESTART_ON_CONTACT=1 (node process restart after replace).
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


def _require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        print(f"contact_renew_preflight: missing env {name}", file=sys.stderr)
        sys.exit(2)
    return value


def _run(command: list[str]) -> None:
    print("+", " ".join(command), flush=True)
    subprocess.run(command, check=True, text=True)


def _openssl_time(certificate_path: Path, which: str) -> datetime:
    """Return notBefore/notAfter as aware UTC datetime via openssl."""
    flag = "-startdate" if which == "notBefore" else "-enddate"
    completed = subprocess.run(
        [
            "openssl",
            "x509",
            "-in",
            str(certificate_path),
            "-noout",
            flag,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    # notBefore=Mar  4 12:00:00 2026 GMT
    _, _, raw = completed.stdout.strip().partition("=")
    raw = raw.strip().replace("  ", " ")
    if raw.endswith(" GMT") or raw.endswith(" UTC"):
        raw = raw[:-4].strip()
    parsed = datetime.strptime(raw, "%b %d %H:%M:%S %Y")
    return parsed.replace(tzinfo=timezone.utc)


def _needs_renew(certificate_path: Path) -> bool:
    if os.environ.get("FEDLAB_CONTACT_RENEW_FORCE") == "1":
        return True
    not_before = _openssl_time(certificate_path, "notBefore")
    not_after = _openssl_time(certificate_path, "notAfter")
    lifetime = not_after - not_before
    threshold = not_before + lifetime / 2
    now = datetime.now(timezone.utc)
    print(
        f"contact_renew_preflight: notBefore={not_before.isoformat()} "
        f"notAfter={not_after.isoformat()} threshold={threshold.isoformat()} "
        f"now={now.isoformat()}",
        flush=True,
    )
    return now >= threshold


def main() -> int:
    if os.environ.get("FEDLAB_SKIP_CONTACT_RENEW") == "1":
        print("contact_renew_preflight: skipped (FEDLAB_SKIP_CONTACT_RENEW=1)", flush=True)
        return 0

    certificate_path = Path(_require_env("CRT"))
    private_key_path = Path(_require_env("KEY"))
    _require_env("STEPPATH")
    role = _require_env("FEDLAB_ROLE")
    fbm_path = _require_env("FBM_PATH")
    fbm_component = _require_env("FBM_COMPONENT")

    if not certificate_path.is_file() or not private_key_path.is_file():
        print(
            f"contact_renew_preflight: leaf missing ({certificate_path})",
            file=sys.stderr,
        )
        return 2

    if not _needs_renew(certificate_path):
        print("contact_renew_preflight: below T/2 — no renew", flush=True)
        # Still push current public cert so peers stay in sync.
        return subprocess.call(
            [sys.executable, "/opt/fedlab/scripts/10_contact_renew/cert_push.py"]
        )

    print("contact_renew_preflight: age >= T/2 — renewing", flush=True)
    _run(
        [
            "step",
            "ca",
            "renew",
            str(certificate_path),
            str(private_key_path),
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
    _run(
        [
            sys.executable,
            "/opt/fedlab/scripts/00_oob/sync_tls_chain.py",
        ]
    )

    if role == "node" and os.environ.get("FEDLAB_NODE_RESTART_ON_CONTACT") == "1":
        _run(["fedbiomed", "node", "-p", fbm_path, "restart"])
    elif role == "researcher":
        print(
            "contact_renew_preflight: researcher replace done "
            "(no mid-job gRPC kill; next job picks up disk cert — measure in E2d)",
            flush=True,
        )

    return subprocess.call(
        [sys.executable, "/opt/fedlab/scripts/10_contact_renew/cert_push.py"]
    )


if __name__ == "__main__":
    sys.exit(main())
