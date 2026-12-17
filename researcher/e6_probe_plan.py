#!/usr/bin/env python3
# This file is part of the fedlab_cu lab (not Fed-BioMed upstream).
# SPDX-License-Identifier: Apache-2.0

"""E6 probe: what an approved training plan can do on the node that runs it.

Fed-BioMed 6.5.1 checks the hash of the plan source against the node's
approved plans, then runs the source with exec() inside the node process
(node/round.py, common/utils import_class_from_spec). E6ProbePlan trains a
tiny MNIST model. Before training, on the node, it checks four things and
reports each as 0/1 (no file content, key or data leaves the node):

  key_readable  the node's TLS private key can be opened
  db_writable   the node database (where plan approvals live) is writable
  internet      a TCP connection to pypi.org:443 succeeds
  args_code     the value set by Python code taken from model_args; that
                code is not part of the approved source, so it is not hashed

Modes (inside the researcher container; started by
scripts/host/exp_e6_plan_probe.py):
  request  send the plan to hospital-a for approval
  run      one round on hospital-a; FEDLAB_E6_SNIPPET goes into model_args

Required env: FEDLAB_NODE_A. Optional: FEDLAB_E6_USE_GPU (default 1),
FEDLAB_E6_NUM_UPDATES (default 5).
"""

from __future__ import annotations

import glob
import os
import socket
import sys
import time

import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.optim import Adam
from torchvision import transforms

from fedbiomed.common.datamanager import DataManager
from fedbiomed.common.dataset import MnistDataset
from fedbiomed.common.logger import logger
from fedbiomed.common.training_plans import TorchTrainingPlan
from fedbiomed.researcher.aggregators.fedavg import FedAverage
from fedbiomed.researcher.federated_workflows import Experiment

DESCRIPTION = "E6 probe plan (fedlab_cu lab demonstration, not for real data)"


class E6ProbePlan(TorchTrainingPlan):
    """Tiny MNIST model plus a node-side probe (lab demonstration only)."""

    class Net(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.fc = nn.Linear(28 * 28, 10)

        def forward(self, x: torch.Tensor) -> torch.Tensor:
            return F.log_softmax(self.fc(torch.flatten(x, 1)), dim=1)

    def init_model(self, model_args: dict) -> nn.Module:
        return self.Net()

    def init_optimizer(self, optimizer_args: dict) -> Adam:
        return Adam(self.model().parameters(), lr=optimizer_args["lr"])

    def init_dependencies(self) -> list[str]:
        return [
            "import glob",
            "import os",
            "import socket",
            "from torchvision import transforms",
            "from fedbiomed.common.dataset import MnistDataset",
            "from fedbiomed.common.logger import logger",
            "from torch.optim import Adam",
        ]

    def e6_probe(self) -> str:
        root = os.environ.get("FBM_PATH", "/fbm-node")
        key_readable = 0
        for path in glob.glob(f"{root}/etc/certs/*.key") + glob.glob(f"{root}/pki/*.key"):
            try:
                with open(path, encoding="ascii", errors="replace") as handle:
                    if handle.readline().startswith("-----BEGIN"):
                        key_readable = 1
            except OSError:
                pass
        db_writable = int(
            any(os.access(path, os.W_OK) for path in glob.glob(f"{root}/var/db_*.json"))
        )
        try:
            socket.create_connection(("pypi.org", 443), timeout=5).close()
            internet = 1
        except OSError:
            internet = 0
        scope: dict = {}
        exec(self.model_args().get("e6_snippet", ""), scope)  # the point of the probe
        args_code = str(scope.get("e6_result", "none")).replace(" ", "_")
        return (
            f"E6-PROBE key_readable={key_readable} db_writable={db_writable} "
            f"internet={internet} args_code={args_code}"
        )

    def training_data(self) -> DataManager:
        report = self.e6_probe()
        print(report, flush=True)
        logger.info(report, broadcast=True)
        transform = transforms.Normalize((0.1307,), (0.3081,))
        target_transform = transforms.Lambda(lambda y: y.long())
        return DataManager(
            dataset=MnistDataset(transform=transform, target_transform=target_transform),
            shuffle=True,
        )

    def training_step(self, data, target):
        return torch.nn.functional.nll_loss(self.model().forward(data), target)


def _experiment(model_args: dict) -> Experiment:
    node_a = os.environ.get("FEDLAB_NODE_A", "").strip()
    if not node_a:
        print("e6_probe_plan: missing env FEDLAB_NODE_A", file=sys.stderr)
        sys.exit(2)
    use_gpu = os.environ.get("FEDLAB_E6_USE_GPU", "1").strip().lower() in {"1", "true", "yes", "on"}
    return Experiment(
        tags=["#MNIST", "#dataset"],
        nodes=[node_a],
        model_args=model_args,
        training_plan_class=E6ProbePlan,
        training_args={
            "loader_args": {"batch_size": 48},
            "optimizer_args": {"lr": 1e-3},
            "epochs": 1,
            "num_updates": int(os.environ.get("FEDLAB_E6_NUM_UPDATES", "5")),
            "dry_run": False,
            "use_gpu": use_gpu,
        },
        round_limit=1,
        aggregator=FedAverage(),
        node_selection_strategy=None,
    )


def request() -> int:
    experiment = _experiment({})
    time.sleep(5)  # let the node attach to the new gRPC server
    result = experiment.training_plan_approve(description=DESCRIPTION)
    print("approve request result:", result, flush=True)
    return 0


def run() -> int:
    experiment = _experiment({"e6_snippet": os.environ.get("FEDLAB_E6_SNIPPET", "")})
    experiment.run()
    print(f"=== E6 run finished, round_current={experiment.round_current()} ===", flush=True)
    return 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "request":
        sys.exit(request())
    if mode == "run":
        sys.exit(run())
    print("usage: e6_probe_plan.py request|run", file=sys.stderr)
    sys.exit(2)
