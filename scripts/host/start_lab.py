#!/usr/bin/env python3
# This file is part of the fedlab_cu lab (not Fed-BioMed upstream).
# SPDX-License-Identifier: Apache-2.0

"""Build and start the lab from a fresh clone (run once, from the repo root).

1. Detect the GPU (nvidia-smi + Docker nvidia runtime). FEDLAB_GPU=0 or 1 overrides.
2. docker compose build + up -d (adds compose.gpu.yaml on GPU hosts).
3. Wait for step-ca. On an empty volume it initializes itself
   (DOCKER_STEPCA_INIT_* in compose.yaml; the password is read from
   secrets/password, generated on first start).
4. Set the CA leaf lifetime to 15 minutes.
5. Print the root CA fingerprint (the out-of-band value that enroll checks).

Safe to re-run: existing volumes are kept, so the CA root stays the same.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import (  # noqa: E402
    CA_CONTAINER,
    LAB_DIR,
    ca_fingerprint,
    ensure_prov_password_file,
    compose,
    die,
    gpu_enabled,
    log,
    set_ca_tls_duration,
    wait_components_ready,
)


def wait_ca(timeout_s: int = 180) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        result = subprocess.run(
            ["docker", "exec", "-u", "step", CA_CONTAINER, "step", "ca", "health"],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0 and result.stdout.strip().startswith("ok"):
            log("start_lab: step-ca is up")
            return
        time.sleep(3)
    compose("logs", "--tail", "50", "ca", check=False)
    die(f"start_lab: step-ca not healthy after {timeout_s}s")


def main() -> int:
    log(f"start_lab: lab directory {LAB_DIR}")
    if gpu_enabled():
        log("start_lab: GPU found — using compose.gpu.yaml")
    else:
        log("start_lab: no GPU — CPU mode (short trains are capped at 100 batches)")
    ensure_prov_password_file()
    compose("build")
    compose("up", "-d")
    wait_ca()
    set_ca_tls_duration("15m")
    wait_ca()
    wait_components_ready()
    fingerprint = ca_fingerprint()
    compose("ps")
    print(
        "\nLab is up.\n"
        f"  Root CA fingerprint: {fingerprint}\n"
        "  Next:\n"
        "    SMOKE_RESET=1 FEDLAB_FAST=1 python3 scripts/host/run_all_smoke.py\n"
        "  Step by step: docs/procedures/host-runners.md",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
