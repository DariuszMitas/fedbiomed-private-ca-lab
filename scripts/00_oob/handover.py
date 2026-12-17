#!/usr/bin/env python3
# This file is part of the fedlab_cu lab (not Fed-BioMed upstream).
# SPDX-License-Identifier: Apache-2.0

"""OOB file exchange via ``docker cp`` + append to ``oob/log.md``.

OOB layout (fixed, no path guessing):

- ``from-container`` → host ``oob/outbox/<dest_name>``
- ``to-container`` → host ``oob/inbox/<dest_name>`` must already exist

Required env: LAB_DIR (host path to this lab repository).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


def _require_env(name: str) -> str:
    """Return env var or exit 2."""
    value = os.environ.get(name)
    if not value:
        print(f"handover: missing env {name}", file=sys.stderr)
        sys.exit(2)
    return value


def main() -> int:
    """Copy one file across host/container and log the move."""
    parser = argparse.ArgumentParser(description="OOB handover (docker cp + log)")
    parser.add_argument("direction", choices=["from-container", "to-container"])
    parser.add_argument("container")
    parser.add_argument("src", help="path inside container")
    parser.add_argument("dest_name", help="filename under oob/outbox or oob/inbox")
    parser.add_argument("from_role")
    parser.add_argument("to_role")
    parser.add_argument("what")
    args = parser.parse_args()

    lab_dir = Path(_require_env("LAB_DIR"))
    oob_dir = lab_dir / "oob"
    log_path = oob_dir / "log.md"
    (oob_dir / "outbox").mkdir(parents=True, exist_ok=True)
    (oob_dir / "inbox").mkdir(parents=True, exist_ok=True)

    if args.direction == "from-container":
        host_path = oob_dir / "outbox" / args.dest_name
        command = ["docker", "cp", f"{args.container}:{args.src}", str(host_path)]
        path_rel = f"oob/outbox/{args.dest_name}"
    else:
        host_path = oob_dir / "inbox" / args.dest_name
        if not host_path.is_file():
            print(f"handover: missing {host_path}", file=sys.stderr)
            return 2
        command = ["docker", "cp", str(host_path), f"{args.container}:{args.src}"]
        path_rel = f"oob/inbox/{args.dest_name}"

    print("+", " ".join(command), flush=True)
    subprocess.run(command, check=True)

    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not log_path.is_file():
        log_path.write_text(
            "| Time (UTC) | From role | To role | What | Path under oob/ | Notes |\n"
            "|---|---|---|---|---|---|\n",
            encoding="utf-8",
        )
    with log_path.open("a", encoding="utf-8") as log_file:
        log_file.write(
            f"| {timestamp} | {args.from_role} | {args.to_role} | {args.what} "
            f"| {path_rel} | {args.direction} |\n"
        )
    print(f"handover logged: {path_rel}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
