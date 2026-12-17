#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""E2d setup — renew+replace on disk, push, node restart (no researcher recreate). No train."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _lib  # noqa: E402
from _lib import (
    R_CONTAINER,
    container_started_at,
    die,
    docker_exec,
    ensure_nodes_gpu,
    leaf_dates,
    log,
    push_all,
    renew_replace_all,
    restart_nodes,
    tee_log_start,
)


def main() -> int:
    tee_log_start("e2d-next-job")
    started_before = container_started_at(R_CONTAINER)
    log(f"E2d: researcher StartedAt before={started_before}")
    leaf_dates(R_CONTAINER, "/fbm-researcher/pki/me.crt")
    fp_before = docker_exec(
        R_CONTAINER,
        "openssl",
        "x509",
        "-in",
        "/fbm-researcher/pki/me.crt",
        "-noout",
        "-fingerprint",
        "-sha256",
        capture=True,
    ).stdout
    log(f"E2d: fp before: {(fp_before or '').strip()}")

    renew_replace_all()
    push_all()
    restart_nodes()

    leaf_dates(R_CONTAINER, "/fbm-researcher/pki/me.crt")
    fp_after = docker_exec(
        R_CONTAINER,
        "openssl",
        "x509",
        "-in",
        "/fbm-researcher/pki/me.crt",
        "-noout",
        "-fingerprint",
        "-sha256",
        capture=True,
    ).stdout
    log(f"E2d: fp after: {(fp_after or '').strip()}")

    started_after = container_started_at(R_CONTAINER)
    log(f"E2d: researcher StartedAt after={started_after}")
    if started_before != started_after:
        die("E2d: researcher was recreated (StartedAt changed) — expected same container")

    ensure_nodes_gpu()
    log(
        "E2d renew done (researcher not recreated). Next:\n"
        "  FEDLAB_CONTACT_RENEW=1 python3 scripts/host/run_short_train.py"
    )
    log(f"E2d setup artifact: {_lib.ARTIFACT_LOG}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
