#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""E2c — Long GPU train with FEDLAB_SKIP_CONTACT_RENEW (survive past notAfter).

Default: 32 epochs × 8 rounds on GPU (about 18 min per hospital on an RTX 4090),
so A crosses the 15m leaf expiry mid-job and B starts after it.
Override with E2C_EPOCHS / E2C_ROUNDS on slower or faster GPUs.
Do not force CPU — wall-clock would be enormous.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _lib  # noqa: E402
from _lib import (
    A_CONTAINER,
    B_CONTAINER,
    R_CONTAINER,
    die,
    ensure_nodes_gpu,
    gpu_enabled,
    leaf_dates,
    log,
    long_train_skip_renew,
    openssl_epoch,
    tee_log_start,
)


def main() -> int:
    tee_log_start("e2c-mid-expiry")
    if not gpu_enabled():
        die("E2c needs a GPU (a CPU run would take hours). E2c is optional; skip it.")
    # Force GPU path; ignore accidental CPU env from older recipes
    if os.environ.get("E2C_FORCE_CPU") == "1" or os.environ.get("FEDLAB_MNIST_USE_GPU") == "0":
        log("E2c: refusing CPU — clearing E2C_FORCE_CPU / FEDLAB_MNIST_USE_GPU=0")
    os.environ["FEDLAB_MNIST_USE_GPU"] = "1"
    os.environ.pop("E2C_FORCE_CPU", None)

    epochs = os.environ.get("E2C_EPOCHS", "32")
    rounds = os.environ.get("E2C_ROUNDS", "8")
    leaf_dates(R_CONTAINER, "/fbm-researcher/pki/me.crt")
    leaf_dates(A_CONTAINER, "/fbm-node/pki/me.crt")
    leaf_dates(B_CONTAINER, "/fbm-node/pki/me.crt")
    first_expiry = min(
        openssl_epoch(R_CONTAINER, "/fbm-researcher/pki/me.crt", "notAfter"),
        openssl_epoch(A_CONTAINER, "/fbm-node/pki/me.crt", "notAfter"),
        openssl_epoch(B_CONTAINER, "/fbm-node/pki/me.crt", "notAfter"),
    )
    ensure_nodes_gpu()
    log(f"E2c: long_train_skip_renew GPU epochs={epochs} rounds={rounds}")
    result = long_train_skip_renew()

    def hhmm(epoch: float) -> str:
        return time.strftime("%H:%M:%S", time.gmtime(epoch)) + "Z"

    log(f"E2c: first leaf expiry {hhmm(first_expiry)}")
    a_done, b_done = float(result["a_finished"]), float(result["b_finished"])
    if a_done:
        log(f"E2c: Hospital A finished {hhmm(a_done)}")
    if b_done:
        log(f"E2c: Hospital B finished {hhmm(b_done)}")
    if a_done and a_done < first_expiry:
        log(
            "E2c WARNING: training finished before the first leaf expired, so it did "
            "not cross expiry. Re-run with fresh leaves and a larger E2C_EPOCHS."
        )
        verdict, code = "INCONCLUSIVE (A finished before expiry)", 2
    elif a_done and not b_done and result["stalled"]:
        verdict, code = (
            "AS EXPECTED: A's open session survived leaf expiry; "
            "B (new connection after expiry) got no answer and was stopped",
            0,
        )
    elif a_done and b_done:
        verdict, code = "DIFFERENT: B also finished after expiry (earlier runs: B hung)", 1
    else:
        verdict, code = "FAILED: A did not finish", 1
    log(f"E2c RESULT: {verdict}")
    log(f"E2c complete. Artifact: {_lib.ARTIFACT_LOG}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
