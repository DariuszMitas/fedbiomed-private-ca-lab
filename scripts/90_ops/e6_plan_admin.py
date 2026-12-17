#!/usr/bin/env python3
# This file is part of the fedlab_cu lab (not Fed-BioMed upstream).
# SPDX-License-Identifier: Apache-2.0

"""Approve or delete the E6 probe plan on this node (matched by description).

Run inside a hospital container (scripts/host/exp_e6_plan_probe.py does it)::

    python3 /tmp/e6_plan_admin.py approve   # lab shortcut for the GUI approve
    python3 /tmp/e6_plan_admin.py delete    # cleanup: remove the probe plan

Only plans whose description contains "E6 probe" are touched. Deleting
(not rejecting) matters: approve_pending_training_plans.py also approves
Rejected plans, so a rejected probe would come back on the next smoke.

Optional env: FBM_PATH (default /fbm-node).
"""

from __future__ import annotations

import os
import sys

from fedbiomed.node.config import NodeConfig
from fedbiomed.node.training_plan_security_manager import TrainingPlanSecurityManager

MARKER = "E6 probe"


def main() -> int:
    action = sys.argv[1] if len(sys.argv) > 1 else ""
    if action not in {"approve", "delete"}:
        print("usage: e6_plan_admin.py approve|delete", file=sys.stderr)
        return 2
    config = NodeConfig(os.environ.get("FBM_PATH", "/fbm-node"))
    manager = TrainingPlanSecurityManager(
        db=config.getpath("default", "db"),
        node_id=config.get("default", "id"),
        node_name=config.get("default", "name"),
        hashing=config.get("security", "hashing_algorithm"),
        tp_approval=config.getbool("security", "training_plan_approval"),
    )
    plans = [
        plan
        for plan in manager.list_training_plans(verbose=False)
        if MARKER in str(plan.get("description", ""))
    ]
    if action == "approve":
        if not plans:
            print("e6_plan_admin: no E6 probe plan on this node", file=sys.stderr)
            return 1
        for plan in plans:
            plan_id = plan["training_plan_id"]
            print(
                f"e6_plan_admin: approving {plan_id} (was {plan.get('training_plan_status')})",
                flush=True,
            )
            manager.approve_training_plan(plan_id, extra_notes="fedlab E6 host runner")
        return 0
    for plan in plans:
        print(f"e6_plan_admin: deleting {plan['training_plan_id']}", flush=True)
        manager.delete_training_plan(plan["training_plan_id"])
    print(f"e6_plan_admin: deleted {len(plans)} E6 probe plan(s)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
