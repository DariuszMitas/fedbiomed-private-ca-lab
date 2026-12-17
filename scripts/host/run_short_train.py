#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Short MNIST train (1 epoch / 1 round). Plan must already be Approved on both nodes.

Env:
  FEDLAB_CONTACT_RENEW=0|1   (default 0)
  FEDLAB_SKIP_CONTACT_RENEW=0|1

After E3a use CONTACT_RENEW=0 — renew belongs in exp_e3a_contact_t2.py.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _lib  # noqa: E402
from _lib import die, ensure_nodes_gpu, log, short_train, tee_log_start


def main() -> int:
    tee_log_start("short-train")
    ensure_nodes_gpu()
    contact = os.environ.get("FEDLAB_CONTACT_RENEW", "0")
    skip = os.environ.get("FEDLAB_SKIP_CONTACT_RENEW", "0")
    log(f"run_short_train: CONTACT_RENEW={contact} SKIP={skip}")
    try:
        short_train(contact, skip)
    except subprocess.CalledProcessError as exc:
        die(
            f"train failed (exit {exc.returncode}). Check researcher output above — "
            "often: plan not Approved, TLS/cert push, or node not ready. "
            "Plan path: request_training_plan.py + GUI or approve_training_plan.py"
        )
    log(f"short_train done. Artifact: {_lib.ARTIFACT_LOG}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
