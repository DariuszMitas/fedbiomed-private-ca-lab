#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""E1 setup only — native FBM certs, OOB register, mutual TLS, nodes GPU.

Does NOT send/approve training plans and does NOT train.
Next: request_training_plan.py → approve (GUI or approve_training_plan.py) → run_short_train.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _lib  # noqa: E402
from _lib import (
    enable_mutual_auth,
    ensure_nodes_gpu,
    generate_researcher_san,
    log,
    oob_register_native,
    restart_components,
    set_node_display_names,
    tee_log_start,
    wait_components_ready,
)


def main() -> int:
    tee_log_start("e1-native-mtls")
    wait_components_ready()
    set_node_display_names("Hospital A", "Hospital B")
    try:
        generate_researcher_san()
    except subprocess.CalledProcessError as exc:
        log(f"generate_researcher_san: non-fatal ({exc})")
    oob_register_native()
    enable_mutual_auth()
    restart_components()
    wait_components_ready()
    ensure_nodes_gpu()
    log(
        "E1 setup done. Next:\n"
        "  python3 scripts/host/request_training_plan.py\n"
        "  # GUI 18485/18486 OR: python3 scripts/host/approve_training_plan.py\n"
        "  FEDLAB_CONTACT_RENEW=0 python3 scripts/host/run_short_train.py"
    )
    log(f"E1 setup artifact: {_lib.ARTIFACT_LOG}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
