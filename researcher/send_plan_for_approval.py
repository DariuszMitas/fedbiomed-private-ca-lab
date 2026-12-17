#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Send MnistTrainingPlan to nodes as Pending approval requests. Exit after send."""
from __future__ import annotations

import os
import sys
import time

os.environ.setdefault("FBM_RESEARCHER_COMPONENT_ROOT", "/fbm-researcher")

from fedbiomed.researcher.aggregators.fedavg import FedAverage
from fedbiomed.researcher.federated_workflows import Experiment

# Import plan from sibling module path after docker cp of run_mnist
sys.path.insert(0, "/tmp")
from run_mnist import MnistTrainingPlan


def main() -> int:
    exp = Experiment(
        tags=["#MNIST", "#dataset"],
        model_args={},
        training_plan_class=MnistTrainingPlan,
        training_args={
            "loader_args": {"batch_size": 48},
            "optimizer_args": {"lr": 1e-3},
            "epochs": 1,
            "dry_run": False,
            "use_gpu": True,
        },
        round_limit=2,
        aggregator=FedAverage(),
        node_selection_strategy=None,
    )
    # Give nodes a few seconds to attach to newly opened gRPC
    time.sleep(5)
    # API (6.5.1): only description — plan comes from Experiment.training_plan_class
    print("calling training_plan_approve(description=...)", flush=True)
    result = exp.training_plan_approve(
        description="Stage 3 MNIST lab plan (MnistTrainingPlan)",
    )
    print("approve request result:", result, flush=True)
    path = exp.training_plan_file(display=False)
    print("training_plan_file:", path, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
