#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""E2b setup — cold re-enroll (mint, enroll, recreate, sync chain, push, restart).

No train. See host-runners.md E2b.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _lib  # noqa: E402
from _lib import (
    A_CONTAINER,
    B_CONTAINER,
    R_CONTAINER,
    compose,
    docker_exec,
    enroll_all,
    ensure_nodes_gpu,
    leaf_dates,
    log,
    mint_tokens,
    push_all,
    restart_nodes,
    set_node_display_names,
    sync_fbm_tls_chain,
    tee_log_start,
    wait_components_ready,
)


def main() -> int:
    tee_log_start("e2b-cold-enroll")
    mint_tokens()
    enroll_all()
    log("E2b: force-recreate R/A/B so ingest picks up new leaves")
    compose("up", "-d", "--force-recreate", "researcher", "hospital-a", "hospital-b")
    time.sleep(12)
    wait_components_ready()
    set_node_display_names("Hospital A", "Hospital B")
    sync_fbm_tls_chain(R_CONTAINER, "/fbm-researcher/pki/me.crt", "/fbm-researcher")
    sync_fbm_tls_chain(A_CONTAINER, "/fbm-node/pki/me.crt", "/fbm-node")
    sync_fbm_tls_chain(B_CONTAINER, "/fbm-node/pki/me.crt", "/fbm-node")
    for label, container, pem in (
        ("R", R_CONTAINER, "/fbm-researcher/etc/certs/server_certificate.pem"),
        ("A", A_CONTAINER, "/fbm-node/etc/certs/FBM_certificate.pem"),
        ("B", B_CONTAINER, "/fbm-node/etc/certs/FBM_certificate.pem"),
    ):
        out = docker_exec(
            container, "bash", "-lc", f"grep -c BEGIN {pem}", capture=True
        )
        log(f"E2b: {label} TLS PEM BEGIN={(out.stdout or '').strip()} (want >=2)")
    push_all()
    log("E2b: restart nodes after push (mTLS peer DB)")
    restart_nodes()
    ensure_nodes_gpu()
    leaf_dates(R_CONTAINER, "/fbm-researcher/pki/me.crt")
    leaf_dates(A_CONTAINER, "/fbm-node/pki/me.crt")
    leaf_dates(B_CONTAINER, "/fbm-node/pki/me.crt")
    log(
        "E2b enroll done. Next:\n"
        "  FEDLAB_CONTACT_RENEW=1 python3 scripts/host/run_short_train.py"
    )
    log(f"E2b setup artifact: {_lib.ARTIFACT_LOG}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
