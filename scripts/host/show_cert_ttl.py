#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Show remaining lifetime of CA/FBM leaves on researcher and both hospitals.

Prints notBefore / notAfter / seconds left (negative = already expired).
Safe to run during a long training job (read-only openssl in containers).
"""

from __future__ import annotations

import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import (  # path insert above is intentional
    A_CONTAINER,
    B_CONTAINER,
    R_CONTAINER,
    docker_exec,
    log,
    openssl_epoch,
)


TARGETS = (
    ("researcher", R_CONTAINER, "/fbm-researcher/pki/me.crt"),
    ("hospital-a", A_CONTAINER, "/fbm-node/pki/me.crt"),
    ("hospital-b", B_CONTAINER, "/fbm-node/pki/me.crt"),
)


def _fmt(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _human(seconds: int) -> str:
    sign = "-" if seconds < 0 else ""
    seconds = abs(seconds)
    minutes, sec = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{sign}{hours}h {minutes}m {sec}s"
    if minutes:
        return f"{sign}{minutes}m {sec}s"
    return f"{sign}{sec}s"


def main() -> int:
    now = int(time.time())
    print(f"now = {_fmt(now)}")
    print(f"{'role':<12} {'notBefore':<24} {'notAfter':<24} {'left':>12}  path")
    print("-" * 100)
    for role, container, crt in TARGETS:
        try:
            docker_exec(container, "test", "-f", crt, check=True)
            not_before = openssl_epoch(container, crt, "notBefore")
            not_after = openssl_epoch(container, crt, "notAfter")
        except Exception as exc:
            log(f"{role}: cannot read {crt}: {exc}")
            print(f"{role:<12} {'(missing/unreachable)':<24}")
            continue
        left = not_after - now
        status = "EXPIRED" if left < 0 else "ok"
        print(
            f"{role:<12} {_fmt(not_before):<24} {_fmt(not_after):<24} "
            f"{_human(left):>12}  {crt}  [{status}]"
        )
        # also show FBM-presented PEM begin count (chain sanity)
        if role == "researcher":
            pem = "/fbm-researcher/etc/certs/server_certificate.pem"
        else:
            pem = "/fbm-node/etc/certs/FBM_certificate.pem"
        try:
            out = docker_exec(
                container, "bash", "-lc", f"grep -c BEGIN {pem} || echo 0", capture=True
            )
            begins = (out.stdout or "").strip().splitlines()[-1]
            print(f"{'':<12} TLS PEM {pem}  BEGIN_CERTIFICATES={begins} (want >=2 after CA enroll)")
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
