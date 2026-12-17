#!/usr/bin/env python3
# This file is part of the fedlab_cu lab (not Fed-BioMed upstream).
# SPDX-License-Identifier: Apache-2.0

"""Forward to ``fedbiomed … certificate`` for OOB peer registration.

Required env: FBM_COMPONENT, FBM_PATH.

Usage::

    register.py list
    register.py check
    register.py register <pk> [component_id]
    register.py upsert <pk> [component_id]
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys


def _require_env(name: str) -> str:
    """Return env var or exit 2."""
    value = os.environ.get(name)
    if not value:
        print(f"register: missing env {name}", file=sys.stderr)
        sys.exit(2)
    return value


def main() -> int:
    """Build one fedbiomed certificate command and run it."""
    parser = argparse.ArgumentParser(description="Fed-BioMed certificate helper")
    parser.add_argument("action", choices=["register", "upsert", "list", "check"])
    parser.add_argument("pk", nargs="?", help="peer public cert path")
    parser.add_argument("component_id", nargs="?", help="optional --component-id")
    args = parser.parse_args()

    fbm_component = _require_env("FBM_COMPONENT")
    fbm_path = _require_env("FBM_PATH")

    if args.action == "list":
        command = [
            "fedbiomed",
            fbm_component,
            "-p",
            fbm_path,
            "certificate",
            "list",
        ]
    elif args.action == "check":
        command = ["fedbiomed", "node", "-p", fbm_path, "certificate", "check"]
    else:
        if not args.pk:
            print("register: pk path required for register/upsert", file=sys.stderr)
            return 2
        command = [
            "fedbiomed",
            fbm_component,
            "-p",
            fbm_path,
            "certificate",
            "register",
            "-pk",
            args.pk,
        ]
        if args.component_id:
            command.extend(["--component-id", args.component_id])
        if args.action == "upsert":
            command.append("--upsert")

    print("+", " ".join(command), flush=True)
    subprocess.run(command, check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
