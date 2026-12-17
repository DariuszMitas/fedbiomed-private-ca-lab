#!/usr/bin/env python3
# This file is part of the fedlab_cu lab (not Fed-BioMed upstream).
# SPDX-License-Identifier: Apache-2.0

"""E6 — what an approved training plan can do on a node, and what a closed network changes.

Fed-BioMed 6.5.1 runs an approved plan with exec() inside the node process.
The probe plan (researcher/e6_probe_plan.py) reports four 0/1 checks from
inside the node: key_readable, db_writable, internet, and args_code (Python
code taken from model_args, which the approval hash does not cover).

1. Leaves of researcher and hospital-a must be valid (renewed here past T/2).
2. The researcher sends the probe plan to hospital-a for approval; the host
   approves it there (lab shortcut, like approve_training_plan.py).
3. Run 1 on the normal network.
4. hospital-a is moved to an internal Docker network on which only the
   researcher and the CA are reachable. Run 2 sends different code in
   model_args under the same approval.
5. Always, also after a failure: hospital-a goes back to fedlab_cu-net, the
   extra network is removed, the probe plan is deleted from the node DBs.

Expected: run 1 key=1 db=1 internet=1, run 2 key=1 db=1 internet=0, and each
run reports its own args_code. Exit 0 = as expected, 1 = different or failed.
About 3–5 minutes. Afterwards a normal train works as before
(python3 scripts/host/run_short_train.py).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lib import (  # noqa: E402
    A_CONTAINER,
    B_CONTAINER,
    CA_CONTAINER,
    LAB_DIR,
    R_CONTAINER,
    die,
    docker_cp,
    docker_exec,
    ensure_nodes_gpu,
    gpu_enabled,
    log,
    openssl_epoch,
    read_node_id,
    renew_past_half_life,
    repair_node_tinydb,
    run,
    tee_log_start,
)

NET = os.environ.get("FEDLAB_NET", "fedlab_cu-net")
ISOLATED = os.environ.get("FEDLAB_E6_NET", "fedlab_cu-e6-isolated")
DEFAULT_A_ALIASES = ["fedlab_cu-hospital-a", "hospital-a", "hospital-a.lab"]
RUN_TIMEOUT_S = int(os.environ.get("FEDLAB_E6_RUN_TIMEOUT", "420"))
PROBE_RE = re.compile(
    r"E6-PROBE key_readable=(\d) db_writable=(\d) internet=(\d) args_code=([A-Za-z0-9_.-]+)"
)
SNIPPET_1 = "e6_result = 'run1-open-network'"
SNIPPET_2 = "e6_result = 'run2-isolated'"
REMOTE_PLAN = "/tmp/e6_probe_plan.py"
REMOTE_ADMIN = "/tmp/e6_plan_admin.py"


def require_live_leaves() -> None:
    now = time.time()
    for role, container, crt in (
        ("researcher", R_CONTAINER, "/fbm-researcher/pki/me.crt"),
        ("hospital-a", A_CONTAINER, "/fbm-node/pki/me.crt"),
    ):
        if openssl_epoch(container, crt, "notAfter") <= now + 60:
            die(
                f"E6: {role} leaf is expired or about to expire — "
                "run python3 scripts/host/exp_e2b_cold_enroll.py first"
            )
    renew_past_half_life(["researcher", "hospital-a"])


def networks_of(container: str) -> dict:
    result = run(
        ["docker", "inspect", container, "--format", "{{json .NetworkSettings.Networks}}"],
        capture=True,
    )
    return json.loads(result.stdout or "{}") or {}


def network_exists(name: str) -> bool:
    return (
        subprocess.run(["docker", "network", "inspect", name], capture_output=True).returncode == 0
    )


def isolate_hospital_a(a_aliases: list[str]) -> None:
    run(
        [
            "docker", "network", "create", "--internal",
            "--label", "lab=fedbiomed-ca", "--label", "fedlab.experiment=e6",
            ISOLATED,
        ]
    )
    run(["docker", "network", "connect", "--alias", "researcher.lab", ISOLATED, R_CONTAINER])
    run(["docker", "network", "connect", "--alias", "ca.lab", ISOLATED, CA_CONTAINER])
    alias_args = [arg for alias in a_aliases for arg in ("--alias", alias)]
    run(["docker", "network", "connect", *alias_args, ISOLATED, A_CONTAINER])
    run(["docker", "network", "disconnect", NET, A_CONTAINER])
    log(f"E6: hospital-a networks now: {sorted(networks_of(A_CONTAINER))}")
    docker_exec(A_CONTAINER, "getent", "hosts", "researcher.lab", check=False)
    docker_exec(
        A_CONTAINER, "sh", "-c",
        "getent hosts pypi.org || echo 'pypi.org: no DNS answer (internal network)'",
        check=False,
    )


def restore_network(a_aliases: list[str]) -> None:
    """Undo isolate_hospital_a; safe to call when nothing was changed."""
    if NET not in networks_of(A_CONTAINER):
        alias_args = [arg for alias in a_aliases for arg in ("--alias", alias)]
        run(["docker", "network", "connect", *alias_args, NET, A_CONTAINER], check=False)
    if network_exists(ISOLATED):
        for container in (A_CONTAINER, R_CONTAINER, CA_CONTAINER):
            if ISOLATED in networks_of(container):
                run(["docker", "network", "disconnect", ISOLATED, container], check=False)
        run(["docker", "network", "rm", ISOLATED], check=False)
    nets = sorted(networks_of(A_CONTAINER))
    log(f"E6: hospital-a networks restored: {nets}")
    if nets != [NET] or network_exists(ISOLATED):
        die(f"E6: network restore incomplete (hospital-a on {nets}); check docker network ls")


def plan_admin(container: str, action: str, *, check: bool) -> int:
    docker_cp(str(LAB_DIR / "scripts/90_ops/e6_plan_admin.py"), f"{container}:{REMOTE_ADMIN}")
    result = docker_exec(
        container, "python3", REMOTE_ADMIN, action, env={"FBM_PATH": "/fbm-node"}, check=check
    )
    return result.returncode


def stop_probe_jobs() -> None:
    docker_exec(
        R_CONTAINER,
        "sh",
        "-c",
        'for d in /proc/[0-9]*; do grep -qa "/tmp/e6_probe_pla[n]" "$d/cmdline" 2>/dev/null '
        '&& kill "${d#/proc/}"; done; true',
        user="root",
        check=False,
    )


def researcher(mode: str, env: dict[str, str], timeout_s: int) -> str:
    cmd = ["docker", "exec", "-u", "fedbiomed"]
    for key, value in env.items():
        cmd += ["-e", f"{key}={value}"]
    cmd += [R_CONTAINER, "python", REMOTE_PLAN, mode]
    print("+", " ".join(cmd), flush=True)
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s)
    except subprocess.TimeoutExpired as exc:
        partial = b"".join(
            part if isinstance(part, bytes) else (part or "").encode()
            for part in (exc.stdout, exc.stderr)
        )
        print(partial.decode("utf-8", "replace"), flush=True)
        stop_probe_jobs()
        die(f"E6: researcher '{mode}' got no answer within {timeout_s}s and was stopped")
    out = (result.stdout or "") + (result.stderr or "")
    print(out, end="", flush=True)
    # Fed-BioMed gRPC may SIGSEGV (139) on interpreter teardown after the work is done.
    if result.returncode not in (0, 139, -11):
        die(f"E6: researcher '{mode}' failed (exit {result.returncode})")
    return out


def probe_report(out: str) -> dict | None:
    matches = PROBE_RE.findall(out)
    if not matches:
        return None
    key, db, net, code = matches[-1]
    return {"key_readable": int(key), "db_writable": int(db), "internet": int(net), "args_code": code}


def run_probe(env: dict[str, str], snippet: str, label: str, attempts: int = 2) -> dict | None:
    for attempt in range(1, attempts + 1):
        out = researcher("run", {**env, "FEDLAB_E6_SNIPPET": snippet}, RUN_TIMEOUT_S)
        report = probe_report(out)
        if report and "=== E6 run finished" in out:
            log(f"E6: {label}: {report}")
            return report
        log(f"E6: {label}: no probe report (attempt {attempt}/{attempts})")
        time.sleep(10)
    return None


def main() -> int:
    tee_log_start("e6-plan-probe")
    if network_exists(ISOLATED):
        log(f"E6: {ISOLATED} left from an earlier run — restoring first")
        restore_network(DEFAULT_A_ALIASES)
    require_live_leaves()
    ensure_nodes_gpu([A_CONTAINER])
    node_a = read_node_id(A_CONTAINER)
    a_aliases = list(networks_of(A_CONTAINER).get(NET, {}).get("Aliases") or DEFAULT_A_ALIASES)
    env = {
        "FEDLAB_NODE_A": node_a,
        "FEDLAB_E6_USE_GPU": "1" if gpu_enabled() else "0",
        "FEDLAB_E6_NUM_UPDATES": os.environ.get("FEDLAB_E6_NUM_UPDATES", "5"),
    }
    docker_cp(str(LAB_DIR / "researcher/e6_probe_plan.py"), f"{R_CONTAINER}:{REMOTE_PLAN}")

    reports: dict[int, dict | None] = {}
    try:
        log("E6 step 1/4: send the probe plan to hospital-a for approval, approve it there")
        out = researcher("request", env, 180)
        if "approve request result:" not in out:
            die("E6: the approval request was not sent")
        plan_admin(A_CONTAINER, "approve", check=True)

        log("E6 step 2/4: run 1 on the normal network")
        reports[1] = run_probe(env, SNIPPET_1, "run 1 (normal network)")

        log("E6 step 3/4: move hospital-a to an internal network (researcher and CA only)")
        renew_past_half_life(["researcher", "hospital-a"])
        isolate_hospital_a(a_aliases)

        log("E6 step 4/4: run 2 on the internal network, different code in model_args")
        reports[2] = run_probe(env, SNIPPET_2, "run 2 (internal network)")
    finally:
        log("E6 cleanup: network back to normal, probe plan deleted from node DBs")
        restore_network(a_aliases)
        for container in (A_CONTAINER, B_CONTAINER):
            try:
                plan_admin(container, "delete", check=False)
                repair_node_tinydb(container)
            except subprocess.CalledProcessError as exc:
                log(f"E6 cleanup: {container}: {exc}")
        stop_probe_jobs()

    print("\nE6 summary                 key_readable  db_writable  internet  args_code", flush=True)
    for number, label in ((1, "run 1 (normal network)"), (2, "run 2 (internal network)")):
        report = reports.get(number)
        if report:
            print(
                f"{label:<26} {report['key_readable']:>12}  {report['db_writable']:>11}  "
                f"{report['internet']:>8}  {report['args_code']}",
                flush=True,
            )
        else:
            print(f"{label:<26} no probe report", flush=True)

    r1, r2 = reports.get(1), reports.get(2)
    if not r1 or not r2:
        missing = "run 1" if not r1 else "run 2"
        log(f"E6 RESULT: FAILED: no probe report from {missing}")
        return 1
    as_expected = (
        (r1["key_readable"], r1["db_writable"], r1["internet"]) == (1, 1, 1)
        and (r2["key_readable"], r2["db_writable"], r2["internet"]) == (1, 1, 0)
        and r1["args_code"] == "run1-open-network"
        and r2["args_code"] == "run2-isolated"
    )
    if as_expected:
        log(
            "E6 RESULT: AS EXPECTED: the approved plan could read the node key, could write "
            "the approval DB and ran code from model_args (different code in each run, same "
            "approval); the internal network blocked only the internet check"
        )
        return 0
    log("E6 RESULT: DIFFERENT: see the summary table above")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
