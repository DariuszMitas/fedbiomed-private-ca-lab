#!/usr/bin/env python3
# This file is part of the fedlab_cu lab (not Fed-BioMed upstream).
# SPDX-License-Identifier: Apache-2.0

"""Collect Docker logs for fedlab_cu containers into docs/reports/artifacts.

Usage on the Docker host::

    LAB_DIR="$PWD" python3 scripts/90_ops/collect_logs.py stage-2

Required env: LAB_DIR. Required argv: experiment label.
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

CONTAINERS = (
    "fedlab_cu-ca",
    "fedlab_cu-researcher",
    "fedlab_cu-hospital-a",
    "fedlab_cu-hospital-b",
)


def _require_env(name: str) -> str:
    """Return env var or exit 2."""
    value = os.environ.get(name)
    if not value:
        print(f"collect_logs: missing env {name}", file=sys.stderr)
        sys.exit(2)
    return value


def main() -> int:
    """Write per-container logs and compose ps under artifacts/."""
    if len(sys.argv) < 2:
        print("usage: collect_logs.py <label>", file=sys.stderr)
        return 2

    label = sys.argv[1]
    lab_dir = Path(_require_env("LAB_DIR"))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = lab_dir / "docs" / "reports" / "artifacts" / f"{label}-{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)

    running = set(
        subprocess.run(
            ["docker", "ps", "--format", "{{.Names}}"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.splitlines()
    )

    for name in CONTAINERS:
        if name not in running:
            print(f"collect_logs: skip {name} (not running)", flush=True)
            continue
        log_path = out_dir / f"{name}.log"
        with log_path.open("w", encoding="utf-8") as log_file:
            subprocess.run(
                ["docker", "logs", name],
                stdout=log_file,
                stderr=subprocess.STDOUT,
                check=True,
            )

    ps_path = out_dir / "compose-ps.txt"
    with ps_path.open("w", encoding="utf-8") as ps_file:
        subprocess.run(
            [
                "docker",
                "compose",
                "-p",
                "fedlab_cu",
                "-f",
                str(lab_dir / "compose.yaml"),
                "ps",
            ],
            stdout=ps_file,
            stderr=subprocess.STDOUT,
            check=True,
        )

    print(f"logs collected under {out_dir}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
