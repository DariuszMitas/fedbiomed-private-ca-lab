#!/usr/bin/env python3
# This file is part of the fedlab_cu lab (not Fed-BioMed upstream).
# SPDX-License-Identifier: Apache-2.0

"""Copy full leaf+intermediate chain into Fed-BioMed's TLS public_key PEM.

``fedbiomed … certificate replace`` often installs only the leaf into
``etc/certs/*.pem``. gRPC then presents a leaf signed by the step-ca
Intermediate without sending that intermediate → peers fail with
CERTIFICATE_VERIFY_FAILED / unable to get local issuer certificate.

Required env: CRT, FBM_PATH.
"""

from __future__ import annotations

import configparser
import os
import shutil
import sys
from pathlib import Path


def _require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        print(f"sync_tls_chain: missing env {name}", file=sys.stderr)
        sys.exit(2)
    return value


def main() -> int:
    crt = Path(_require_env("CRT"))
    fbm_path = Path(_require_env("FBM_PATH"))
    if not crt.is_file():
        print(f"sync_tls_chain: missing {crt}", file=sys.stderr)
        return 2

    config = configparser.ConfigParser()
    config_path = fbm_path / "etc" / "config.ini"
    if not config.read(config_path):
        print(f"sync_tls_chain: cannot read {config_path}", file=sys.stderr)
        return 2
    rel = config.get("certificate", "public_key", fallback="").strip()
    if not rel:
        print("sync_tls_chain: [certificate] public_key missing", file=sys.stderr)
        return 2
    dest = Path(rel) if Path(rel).is_absolute() else fbm_path / "etc" / rel

    begins = crt.read_text(encoding="utf-8").count("-----BEGIN CERTIFICATE-----")
    shutil.copy2(crt, dest)
    print(f"sync_tls_chain: {crt} -> {dest} (BEGIN count={begins})", flush=True)
    if begins < 2:
        print(
            "sync_tls_chain: WARNING — source has <2 certs; "
            "expect Intermediate missing if leaf is CA-issued",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
