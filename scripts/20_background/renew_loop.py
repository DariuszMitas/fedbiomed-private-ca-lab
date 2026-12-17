#!/usr/bin/env python3
# This file is part of the fedlab_cu lab (not Fed-BioMed upstream).
# SPDX-License-Identifier: Apache-2.0

"""Wait until CRT/KEY exist on disk, then ``exec`` into ``step ca renew --daemon``.

Required env (Compose / Dockerfile): CRT, KEY, HOOK, STEPPATH.

Waiting for the files is part of the lab timeline (enrollment happens later),
not a config fallback: the *paths* must already be set.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path


def _require_env(name: str) -> str:
    """Return env var or exit 2."""
    value = os.environ.get(name)
    if not value:
        print(f"renew_loop: missing env {name}", file=sys.stderr)
        sys.exit(2)
    return value


def main() -> int:
    """Block until cert files exist, then replace this process with step renew."""
    certificate_path = Path(_require_env("CRT"))
    private_key_path = Path(_require_env("KEY"))
    hook_path = _require_env("HOOK")
    _require_env("STEPPATH")

    print(f"renew_loop: waiting for {certificate_path}", flush=True)
    while not (certificate_path.is_file() and private_key_path.is_file()):
        time.sleep(15)

    # --exec takes ONE command string; crt/key must be inside it (step does not
    # append positional paths to the hook argv).
    exec_cmd = (
        f"{sys.executable} {hook_path} "
        f"{certificate_path} {private_key_path}"
    )
    print(
        f"renew_loop: starting step ca renew --daemon for {certificate_path} "
        f"exec={exec_cmd!r}",
        flush=True,
    )
    os.execvp(
        "step",
        [
            "step",
            "ca",
            "renew",
            str(certificate_path),
            str(private_key_path),
            "--daemon",
            f"--exec={exec_cmd}",
        ],
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
