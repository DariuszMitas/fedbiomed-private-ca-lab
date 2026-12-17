#!/usr/bin/env python3
# This file is part of the fedlab_cu lab (not Fed-BioMed upstream).
# SPDX-License-Identifier: Apache-2.0

"""Approve all Pending (or Rejected) training plans on this node.

Run inside a hospital container::

    python3 /opt/fedlab/scripts/90_ops/approve_pending_training_plans.py

Optional env:
  FBM_PATH — component root (default /fbm-node)
  FEDLAB_APPROVE_STATUSES — comma list Pending,Rejected (default both)
"""

from __future__ import annotations

import os
import sys

from fedbiomed.common.constants import TrainingPlanApprovalStatus
from fedbiomed.node.config import NodeConfig
from fedbiomed.node.training_plan_security_manager import TrainingPlanSecurityManager


def main() -> int:
    fbm_path = os.environ.get("FBM_PATH", "/fbm-node")
    raw = os.environ.get("FEDLAB_APPROVE_STATUSES", "Pending,Rejected")
    wanted: list[TrainingPlanApprovalStatus] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        wanted.append(TrainingPlanApprovalStatus[part.upper()])

    config = NodeConfig(fbm_path)
    manager = TrainingPlanSecurityManager(
        db=config.getpath("default", "db"),
        node_id=config.get("default", "id"),
        node_name=config.get("default", "name"),
        hashing=config.get("security", "hashing_algorithm"),
        tp_approval=config.getbool("security", "training_plan_approval"),
    )
    plans = manager.list_training_plans(
        select_status=wanted or None,
        verbose=True,
    )
    if not plans:
        print("approve_pending: nothing to approve", flush=True)
        return 0

    for plan in plans:
        plan_id = plan["training_plan_id"]
        status = plan.get("training_plan_status")
        print(f"approve_pending: approving {plan_id} (was {status})", flush=True)
        manager.approve_training_plan(plan_id, extra_notes="fedlab host approve_training_plan.py")
    print(f"approve_pending: approved {len(plans)} plan(s)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
