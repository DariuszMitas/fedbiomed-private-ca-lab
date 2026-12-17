#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""E3a setup — wait until natural T/2, renew R+A+B + peer push, restart nodes. No train.

Train separately with CONTACT_RENEW=0 (renew belongs here, not in run_short_train).
Node process restart (not compose recreate) so FBM loads the new leaf after replace.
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
    contact_preflight,
    ensure_nodes_gpu,
    leaf_dates,
    log,
    restart_nodes,
    tee_log_start,
    wait_until_half_life,
)


def main() -> int:
    tee_log_start("e3a-contact-t2")
    leaf_dates(R_CONTAINER, "/fbm-researcher/pki/me.crt")
    wait_until_half_life(R_CONTAINER, "/fbm-researcher/pki/me.crt")
    log("E3a: contact_preflight on researcher / hospital-a / hospital-b")
    contact_preflight(R_CONTAINER)
    contact_preflight(A_CONTAINER)
    contact_preflight(B_CONTAINER)
    log("E3a: restart node processes so they load replaced leaves (researcher stays)")
    restart_nodes()
    ensure_nodes_gpu()
    leaf_dates(R_CONTAINER, "/fbm-researcher/pki/me.crt")
    leaf_dates(A_CONTAINER, "/fbm-node/pki/me.crt")
    leaf_dates(B_CONTAINER, "/fbm-node/pki/me.crt")
    log(
        "E3a preflight done. Next (train only — no renew in short_train):\n"
        "  FEDLAB_CONTACT_RENEW=0 python3 scripts/host/run_short_train.py"
    )
    log(f"E3a setup artifact: {_lib.ARTIFACT_LOG}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
