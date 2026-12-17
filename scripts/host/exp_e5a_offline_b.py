#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""E5a recovery — offline B past TTL, renew fail, enroll B, push. No train.

R and A stay online during the wait and renew whenever they pass T/2, so
they are still valid when B comes back (a single renew before the wait is
not enough: with 5-minute leaves R expired before B finished recovering).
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
    enroll,
    ensure_nodes_gpu,
    leaf_dates,
    log,
    mint_tokens,
    openssl_epoch,
    push_all,
    renew_expect_fail,
    renew_replace_role,
    set_node_display_names,
    tee_log_start,
    wait_components_ready,
    wait_expired_keep_alive,
)


def main() -> int:
    tee_log_start("e5a-offline-b")
    leaf_dates(B_CONTAINER, "/fbm-node/pki/me.crt")
    b_na = openssl_epoch(B_CONTAINER, "/fbm-node/pki/me.crt", "notAfter")

    # Keep R+A alive across the offline wait (B keeps the old notAfter).
    log("E5a: renew R+A (leave B) so peers stay valid while B expires offline")
    renew_replace_role("researcher")
    renew_replace_role("hospital-a")
    compose("restart", "researcher", "hospital-a")
    time.sleep(8)
    wait_components_ready()
    ensure_nodes_gpu()

    log(f"E5a: hospital-b notAfter epoch={b_na} — stopping hospital-b")
    compose("stop", "hospital-b")
    wait_expired_keep_alive(b_na, ["researcher", "hospital-a"])

    log("E5a: starting hospital-b")
    compose("start", "hospital-b")
    time.sleep(8)
    wait_components_ready()

    renew_expect_fail(
        B_CONTAINER, "/fbm-node/step", "/fbm-node/pki/me.crt", "/fbm-node/pki/me.key"
    )
    mint_tokens()
    enroll("hospital-b")
    compose("up", "-d", "--force-recreate", "hospital-b")
    time.sleep(8)
    wait_components_ready()
    push_all()
    set_node_display_names("Hospital A", "Hospital B")
    ensure_nodes_gpu()
    leaf_dates(R_CONTAINER, "/fbm-researcher/pki/me.crt")
    leaf_dates(A_CONTAINER, "/fbm-node/pki/me.crt")
    leaf_dates(B_CONTAINER, "/fbm-node/pki/me.crt")
    log(
        "E5a recovery done. Next (B was recreated — re-approve plan):\n"
        "  python3 scripts/host/request_training_plan.py\n"
        "  python3 scripts/host/approve_training_plan.py\n"
        "  FEDLAB_CONTACT_RENEW=1 python3 scripts/host/run_short_train.py"
    )
    log(f"E5a setup artifact: {_lib.ARTIFACT_LOG}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
