#!/usr/bin/env python3
# This file is part of the fedlab_cu lab (not Fed-BioMed upstream).
# SPDX-License-Identifier: Apache-2.0

"""Plain federation MNIST — Stage 3 GPU (Hospital_A then Hospital_B).

Requires researcher training_args use_gpu=True AND each node GUI gpu
(and ideally gpu_only) enabled. Required env: FBM_RESEARCHER_COMPONENT_ROOT.

When FEDLAB_CONTACT_RENEW=1 (and not FEDLAB_SKIP_CONTACT_RENEW=1), runs
contact_renew_preflight before Experiments (T/2 renew + mTLS peer push).

Optional env:
  FEDLAB_MNIST_USE_GPU=0 — force CPU (not for E2c; E2c stays on GPU)
  FEDLAB_MNIST_EPOCHS / FEDLAB_MNIST_ROUNDS — stretch wall-clock for E2c
  FEDLAB_MNIST_NUM_UPDATES — cap batches per round (replaces epochs; CPU runs)
"""

from __future__ import annotations

import os
import subprocess
import sys

import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.optim import Adam
from torchvision import transforms

from fedbiomed.common.datamanager import DataManager
from fedbiomed.common.dataset import MnistDataset
from fedbiomed.common.training_plans import TorchTrainingPlan
from fedbiomed.researcher.aggregators.fedavg import FedAverage
from fedbiomed.researcher.federated_workflows import Experiment

# Defaults from current lab volumes; override after reset via FEDLAB_NODE_A / FEDLAB_NODE_B
NODE_A = os.environ.get(
    "FEDLAB_NODE_A",
    "NODE_870aa479-6d1f-4c80-ac63-a39a5ab443fa",
)
NODE_B = os.environ.get(
    "FEDLAB_NODE_B",
    "NODE_454ede5a-af4a-4b62-918a-9d212e5cb31f",
)


def _require_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        print(f"run_mnist: missing env {name}", file=sys.stderr)
        sys.exit(2)
    return value


def _truthy(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip().lower() in {"1", "true", "yes", "on"}


def _contact_preflight() -> None:
    if not _truthy("FEDLAB_CONTACT_RENEW"):
        print("run_mnist: contact renew off (FEDLAB_CONTACT_RENEW!=1)", flush=True)
        return
    if _truthy("FEDLAB_SKIP_CONTACT_RENEW"):
        print("run_mnist: skipping contact renew (FEDLAB_SKIP_CONTACT_RENEW)", flush=True)
        return
    script = "/opt/fedlab/scripts/10_contact_renew/contact_renew_preflight.py"
    print(f"run_mnist: contact renew preflight -> {script}", flush=True)
    subprocess.run([sys.executable, script], check=True)


class MnistTrainingPlan(TorchTrainingPlan):
    """Minimal CNN training plan for MNIST (Fed-BioMed tutorial style)."""

    class Net(nn.Module):
        def __init__(self, model_args: dict) -> None:
            super().__init__()
            self.conv1 = nn.Conv2d(1, 32, 3, 1)
            self.conv2 = nn.Conv2d(32, 64, 3, 1)
            self.dropout1 = nn.Dropout(0.25)
            self.dropout2 = nn.Dropout(0.5)
            self.fc1 = nn.Linear(9216, 128)
            self.fc2 = nn.Linear(128, 10)

        def forward(self, x: torch.Tensor) -> torch.Tensor:
            x = self.conv1(x)
            x = F.relu(x)
            x = self.conv2(x)
            x = F.relu(x)
            x = F.max_pool2d(x, 2)
            x = self.dropout1(x)
            x = torch.flatten(x, 1)
            x = self.fc1(x)
            x = F.relu(x)
            x = self.dropout2(x)
            x = self.fc2(x) 
            return F.log_softmax(x, dim=1)

    def init_model(self, model_args: dict) -> nn.Module:
        return self.Net(model_args=model_args)

    def init_optimizer(self, optimizer_args: dict) -> Adam:
        return Adam(self.model().parameters(), lr=optimizer_args["lr"])

    def init_dependencies(self) -> list[str]:
        return [
            "from torchvision import transforms",
            "from fedbiomed.common.dataset import MnistDataset",
            "from torch.optim import Adam",
        ]

    def training_data(self) -> DataManager:
        transform = transforms.Normalize((0.1307,), (0.3081,))
        target_transform = transforms.Lambda(lambda y: y.long())
        return DataManager(
            dataset=MnistDataset(
                transform=transform,
                target_transform=target_transform,
            ),
            shuffle=True,
        )

    def training_step(self, data, target):
        output = self.model().forward(data)
        loss = torch.nn.functional.nll_loss(output, target)
        return loss


def _run_one(label: str, node_id: str, *, use_gpu: bool, epochs: int, rounds: int) -> None:
    tags = ["#MNIST", "#dataset"]
    training_args = {
        "loader_args": {"batch_size": 48},
        "optimizer_args": {"lr": 1e-3},
        "epochs": epochs,
        "dry_run": False,
        # Researcher asks for GPU; node must also have gui gpu / gpu_only.
        "use_gpu": use_gpu,
    }
    num_updates = os.environ.get("FEDLAB_MNIST_NUM_UPDATES")
    if num_updates:
        # Fed-BioMed: num_updates takes precedence over epochs.
        training_args["num_updates"] = int(num_updates)
    print(
        f"=== Starting experiment on {label} ({node_id}) — "
        f"{rounds} rounds, epochs={epochs}, use_gpu={use_gpu} ===",
        flush=True,
    )
    experiment = Experiment(
        tags=tags,
        nodes=[node_id],
        model_args={},
        training_plan_class=MnistTrainingPlan,
        training_args=training_args,
        round_limit=rounds,
        aggregator=FedAverage(),
        node_selection_strategy=None,
    )
    experiment.run()
    print(
        f"=== Finished {label}. round_current={experiment.round_current()} ===",
        flush=True,
    )


def main() -> int:
    _require_env("FBM_RESEARCHER_COMPONENT_ROOT")

    use_gpu = _truthy("FEDLAB_MNIST_USE_GPU", "1")
    epochs = int(os.environ.get("FEDLAB_MNIST_EPOCHS", "2"))
    rounds = int(os.environ.get("FEDLAB_MNIST_ROUNDS", "4"))

    # One GPU: A fully, then B. Preflight before EACH hospital — a leaf can
    # die during A's job; B opens a new TLS session and needs a live cert
    # (E2c with FEDLAB_SKIP_CONTACT_RENEW=1 skips on purpose to measure that).
    _contact_preflight()
    _run_one("Hospital_A", NODE_A, use_gpu=use_gpu, epochs=epochs, rounds=rounds)
    _contact_preflight()
    _run_one("Hospital_B", NODE_B, use_gpu=use_gpu, epochs=epochs, rounds=rounds)
    return 0



if __name__ == "__main__":
    sys.exit(main())
