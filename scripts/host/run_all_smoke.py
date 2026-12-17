#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Smoke: host-runners order E1→E2→E2b→E2d→E3a→E5a→E5b (E2c skipped — long mid-expiry).

Env:
  SMOKE_RESET=1           — reset R/A/B volumes first
  FEDLAB_FAST=1           — temporary CA leaf TTL 5m + expiry margin 5s (restored to 15m)
  FEDLAB_PROV_PASSWORD    — optional; default is secrets/password (made by start_lab.py)
  FINGERPRINT             — optional; default is read from the CA container
  FEDLAB_GPU=0|1          — optional; default auto-detects an NVIDIA GPU
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

HOST = Path(__file__).resolve().parent


def _run(script: str, env: dict[str, str] | None = None) -> None:
    merged = os.environ.copy()
    if env:
        merged.update(env)
    cmd = [sys.executable, str(HOST / script)]
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, env=merged)


def main() -> int:
    sys.path.insert(0, str(HOST))
    from _lib import deploy_contact_renew_scripts, log, set_ca_tls_duration

    fast = os.environ.get("FEDLAB_FAST", "").strip() in {"1", "true", "yes", "on"}
    if fast:
        os.environ.setdefault("FEDLAB_EXPIRY_MARGIN", "5")
        # 5m: T/2≈2.5m — enough for enroll+train; E5 waits stay minutes not quarter-hours.
        log("smoke: FEDLAB_FAST=1 → CA TLS duration 5m for this run (restore 15m after)")
        set_ca_tls_duration("5m")

    try:
        if os.environ.get("SMOKE_RESET") == "1":
            _run("reset_lab_baseline.py", {"RESET_LAB_I_MEAN_IT": "1"})

        # Images may lag git — push reloadable ingest into live containers.
        deploy_contact_renew_scripts()

        # E1
        _run("exp_e1_native_mtls.py")
        _run("request_training_plan.py")
        _run("approve_training_plan.py")
        _run("run_short_train.py", {"FEDLAB_CONTACT_RENEW": "0"})

        # E2
        _run("exp_e2_ca_enroll.py")
        _run("run_short_train.py", {"FEDLAB_CONTACT_RENEW": "1"})

        # E2b
        _run("exp_e2b_cold_enroll.py")
        _run("request_training_plan.py")
        _run("approve_training_plan.py")
        _run("run_short_train.py", {"FEDLAB_CONTACT_RENEW": "1"})

        # E2d
        _run("exp_e2d_next_job.py")
        _run("run_short_train.py", {"FEDLAB_CONTACT_RENEW": "1"})

        # E3a — renew in exp; train without renew
        _run("exp_e3a_contact_t2.py")
        _run("run_short_train.py", {"FEDLAB_CONTACT_RENEW": "0"})

        # E5a / E5b (recreate B / all → re-approve plan)
        _run("exp_e5a_offline_b.py")
        _run("request_training_plan.py")
        _run("approve_training_plan.py")
        _run("run_short_train.py", {"FEDLAB_CONTACT_RENEW": "1"})
        _run("exp_e5b_cold_all.py")
        _run("request_training_plan.py")
        _run("approve_training_plan.py")
        _run("run_short_train.py", {"FEDLAB_CONTACT_RENEW": "1"})

        print("smoke: finished E1→E2→E2b→E2d→E3a→E5a→E5b (E2c skipped)", flush=True)
        return 0
    finally:
        if fast:
            log("smoke: restoring CA TLS duration 15m")
            try:
                set_ca_tls_duration("15m")
            except Exception as exc:
                log(f"smoke: WARN restore 15m failed: {exc}")


if __name__ == "__main__":
    raise SystemExit(main())
