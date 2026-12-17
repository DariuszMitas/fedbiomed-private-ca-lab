#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Set display names on hospital nodes: Hospital A / Hospital B.

Fed-BioMed keeps a separate human ``name`` next to the technical NODE_… id.
After reset/recreate the default is \"Default Node Name\" — training logs then
look anonymous. Run this anytime (safe during idle); restart nodes so GUI picks up.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import ensure_nodes_gpu, log, restart_nodes, set_node_display_names, tee_log_start


def main() -> int:
    tee_log_start("set-node-names")
    name_a = os.environ.get("FEDLAB_NODE_NAME_A", "Hospital A")
    name_b = os.environ.get("FEDLAB_NODE_NAME_B", "Hospital B")
    set_node_display_names(name_a, name_b)
    log("Restarting nodes so status/GUI show the new names")
    restart_nodes()
    ensure_nodes_gpu()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
