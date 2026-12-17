#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Wipe Fed-BioMed volumes (keep CA). Requires RESET_LAB_I_MEAN_IT=1."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import (
    log,
    reset_fbm_volumes_keep_ca,
    set_node_display_names,
    tee_log_start,
    wait_components_ready,
)


def main() -> int:
    tee_log_start("reset-baseline")
    reset_fbm_volumes_keep_ca()
    wait_components_ready()
    set_node_display_names("Hospital A", "Hospital B")
    log("reset_lab_baseline: done (native FBM disks; CA intact; node names set)")
    log("Next: python3 scripts/host/exp_e1_native_mtls.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
