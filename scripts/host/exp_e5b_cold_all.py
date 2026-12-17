#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""E5b recovery — wait all expired, renew fail R, mint, enroll_all, recreate, push. No train."""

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
    enroll_all,
    ensure_nodes_gpu,
    leaf_dates,
    log,
    mint_tokens,
    push_all,
    renew_expect_fail,
    tee_log_start,
    wait_components_ready,
    wait_until_expired,
)


def main() -> int:
    tee_log_start("e5b-cold-all")
    leaf_dates(R_CONTAINER, "/fbm-researcher/pki/me.crt")
    leaf_dates(A_CONTAINER, "/fbm-node/pki/me.crt")
    leaf_dates(B_CONTAINER, "/fbm-node/pki/me.crt")

    wait_until_expired(R_CONTAINER, "/fbm-researcher/pki/me.crt")
    wait_until_expired(A_CONTAINER, "/fbm-node/pki/me.crt")
    wait_until_expired(B_CONTAINER, "/fbm-node/pki/me.crt")

    renew_expect_fail(
        R_CONTAINER,
        "/fbm-researcher/step",
        "/fbm-researcher/pki/me.crt",
        "/fbm-researcher/pki/me.key",
    )
    mint_tokens()
    enroll_all()
    compose("up", "-d", "--force-recreate", "researcher", "hospital-a", "hospital-b")
    time.sleep(12)
    wait_components_ready()
    push_all()
    ensure_nodes_gpu()
    leaf_dates(R_CONTAINER, "/fbm-researcher/pki/me.crt")
    leaf_dates(A_CONTAINER, "/fbm-node/pki/me.crt")
    leaf_dates(B_CONTAINER, "/fbm-node/pki/me.crt")
    log(
        "E5b recovery done. Next:\n"
        "  FEDLAB_CONTACT_RENEW=1 python3 scripts/host/run_short_train.py"
    )
    log(f"E5b setup artifact: {_lib.ARTIFACT_LOG}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
