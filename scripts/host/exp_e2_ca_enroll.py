#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""E2 setup — mint OTTs, enroll CA leaves, sync TLS chain, push, restart nodes.

Under mutual TLS + step-ca Intermediate:
  - ``certificate replace`` often leaves only the leaf in etc/certs →
    CERTIFICATE_VERIFY_FAILED / unable to get local issuer certificate
  - after push, nodes must restart to reload peer TinyDB

No train. Next: request/approve if needed → run_short_train.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _lib  # noqa: E402
from _lib import (
    A_CONTAINER,
    B_CONTAINER,
    R_CONTAINER,
    enroll_all,
    ensure_nodes_gpu,
    leaf_dates,
    log,
    mint_tokens,
    push_all,
    restart_components,
    restart_nodes,
    sync_fbm_tls_chain,
    tee_log_start,
    wait_components_ready,
)


def main() -> int:
    tee_log_start("e2-ca-enroll")
    mint_tokens()
    enroll_all()
    restart_components()
    wait_components_ready()
    sync_fbm_tls_chain(R_CONTAINER, "/fbm-researcher/pki/me.crt", "/fbm-researcher")
    sync_fbm_tls_chain(A_CONTAINER, "/fbm-node/pki/me.crt", "/fbm-node")
    sync_fbm_tls_chain(B_CONTAINER, "/fbm-node/pki/me.crt", "/fbm-node")
    push_all()
    log("E2: restart nodes after push so mTLS peer DB is loaded")
    restart_nodes()
    ensure_nodes_gpu()
    leaf_dates(R_CONTAINER, "/fbm-researcher/pki/me.crt")
    leaf_dates(A_CONTAINER, "/fbm-node/pki/me.crt")
    leaf_dates(B_CONTAINER, "/fbm-node/pki/me.crt")
    log(
        "E2 enroll done. Next (plan already Approved from E1? skip request/approve):\n"
        "  python3 scripts/host/request_training_plan.py\n"
        "  python3 scripts/host/approve_training_plan.py   # or GUI\n"
        "  FEDLAB_CONTACT_RENEW=1 python3 scripts/host/run_short_train.py"
    )
    log(f"E2 setup artifact: {_lib.ARTIFACT_LOG}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
