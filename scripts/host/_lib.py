#!/usr/bin/env python3
# This file is part of the fedlab_cu lab (not Fed-BioMed upstream).
# SPDX-License-Identifier: Apache-2.0

"""Host-side helpers for fedlab_cu experiment runners (orchestrate docker on the lab host)."""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence


# Repository root = two levels above scripts/host/ (works from any clone path).
LAB_DIR = Path(os.environ.get("LAB_DIR", str(Path(__file__).resolve().parents[2])))
COMPOSE_FILE = Path(os.environ.get("COMPOSE_FILE", str(LAB_DIR / "compose.yaml")))
COMPOSE_GPU_FILE = LAB_DIR / "compose.gpu.yaml"
COMPOSE_PROJECT = os.environ.get("COMPOSE_PROJECT", "fedlab_cu")
ARTIFACT_DIR = Path(
    os.environ.get("ARTIFACT_DIR", str(LAB_DIR / "docs/reports/artifacts"))
)
CA_CONTAINER = os.environ.get("CA_CONTAINER", "fedlab_cu-ca")
R_CONTAINER = os.environ.get("R_CONTAINER", "fedlab_cu-researcher")
A_CONTAINER = os.environ.get("A_CONTAINER", "fedlab_cu-hospital-a")
B_CONTAINER = os.environ.get("B_CONTAINER", "fedlab_cu-hospital-b")

ARTIFACT_LOG: Path | None = None


class _Tee:
    def __init__(self, *streams):
        self.streams = streams

    def write(self, data: str) -> int:
        for stream in self.streams:
            stream.write(data)
            stream.flush()
        return len(data)

    def flush(self) -> None:
        for stream in self.streams:
            stream.flush()


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def die(msg: str) -> None:
    log(f"ERROR: {msg}")
    raise SystemExit(1)


def run(
    cmd: Sequence[str],
    *,
    check: bool = True,
    capture: bool = False,
    env: dict[str, str] | None = None,
    input_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    print("+", " ".join(cmd), flush=True)
    merged = os.environ.copy()
    if env:
        merged.update(env)
    return subprocess.run(
        list(cmd),
        check=check,
        text=True,
        capture_output=capture,
        env=merged,
        input=input_text,
    )


_GPU: bool | None = None
_FINGERPRINT: str | None = None


def gpu_enabled() -> bool:
    """FEDLAB_GPU=1/0 forces the choice; otherwise use the GPU when nvidia-smi
    lists a device and Docker has the nvidia runtime."""
    global _GPU
    if _GPU is None:
        forced = os.environ.get("FEDLAB_GPU", "").strip().lower()
        if forced in {"1", "true", "yes", "on"}:
            _GPU = True
        elif forced in {"0", "false", "no", "off"}:
            _GPU = False
        else:
            try:
                smi = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True)
                info = subprocess.run(
                    ["docker", "info", "--format", "{{json .Runtimes}}"],
                    capture_output=True,
                    text=True,
                )
                _GPU = smi.returncode == 0 and "GPU" in smi.stdout and "nvidia" in info.stdout
            except FileNotFoundError:
                _GPU = False
    return _GPU


def compose_files() -> list[str]:
    files = ["-f", str(COMPOSE_FILE)]
    if gpu_enabled():
        files += ["-f", str(COMPOSE_GPU_FILE)]
    return files


def compose(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return run(
        ["docker", "compose", "-p", COMPOSE_PROJECT, *compose_files(), *args],
        check=check,
    )


def ca_fingerprint() -> str:
    """Root CA fingerprint: FINGERPRINT env (the out-of-band value), else read
    from the CA container of this clone."""
    global _FINGERPRINT
    if _FINGERPRINT is None:
        value = os.environ.get("FINGERPRINT", "").strip()
        if not value:
            result = subprocess.run(
                [
                    "docker", "exec", "-u", "step", CA_CONTAINER,
                    "step", "certificate", "fingerprint", "/home/step/certs/root_ca.crt",
                ],
                capture_output=True,
                text=True,
            )
            value = result.stdout.strip()
            if result.returncode != 0 or not value:
                die(f"ca_fingerprint: cannot read root CA from {CA_CONTAINER}: {result.stderr.strip()}")
        _FINGERPRINT = value
        log(f"ca_fingerprint: {_FINGERPRINT}")
    return _FINGERPRINT


def docker_exec(
    container: str,
    *args: str,
    user: str = "fedbiomed",
    env: dict[str, str] | None = None,
    check: bool = True,
    detach: bool = False,
    capture: bool = False,
) -> subprocess.CompletedProcess[str]:
    cmd = ["docker", "exec"]
    if detach:
        cmd.append("-d")
    if user:
        cmd.extend(["-u", user])
    if env:
        for key, value in env.items():
            cmd.extend(["-e", f"{key}={value}"])
    cmd.append(container)
    cmd.extend(args)
    return run(cmd, check=check, capture=capture)


def docker_cp(src: str, dest: str) -> None:
    run(["docker", "cp", src, dest])


PROV_PASSWORD_FILE = LAB_DIR / "secrets" / "password"


def ensure_prov_password_file() -> Path:
    """Create secrets/password on first start; keep it afterwards.

    The value is FEDLAB_PROV_PASSWORD if set, else a random one. step-ca reads
    the file when it initializes an empty volume (compose.yaml), and
    require_prov_password() reads it for token minting. The directory is
    0700; the file is 0644 so the step user in the container can read it.
    """
    if not PROV_PASSWORD_FILE.is_file():
        PROV_PASSWORD_FILE.parent.mkdir(mode=0o700, exist_ok=True)
        password = os.environ.get("FEDLAB_PROV_PASSWORD", "").strip() or secrets.token_urlsafe(24)
        PROV_PASSWORD_FILE.write_text(password + "\n", encoding="utf-8")
        PROV_PASSWORD_FILE.chmod(0o644)
        log(f"generated {PROV_PASSWORD_FILE} (random CA/provisioner password; not in git)")
    return PROV_PASSWORD_FILE


def require_prov_password() -> str:
    """Provisioner password: FEDLAB_PROV_PASSWORD_FILE, then env, then secrets/password."""
    path = os.environ.get("FEDLAB_PROV_PASSWORD_FILE", "").strip()
    candidate = Path(path) if path else None
    if candidate is None or not candidate.is_file():
        password = os.environ.get("FEDLAB_PROV_PASSWORD", "").strip()
        if password:
            return password
        candidate = PROV_PASSWORD_FILE
    if not candidate.is_file():
        die(f"no provisioner password: run scripts/host/start_lab.py once ({PROV_PASSWORD_FILE})")
    password = candidate.read_text(encoding="utf-8").strip()
    os.environ["FEDLAB_PROV_PASSWORD"] = password
    return password


def tee_log_start(name: str) -> Path:
    global ARTIFACT_LOG
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    ARTIFACT_LOG = ARTIFACT_DIR / f"{name}-{stamp}.log"
    handle = ARTIFACT_LOG.open("a", encoding="utf-8")
    sys.stdout = _Tee(sys.__stdout__, handle)  # type: ignore[assignment]
    sys.stderr = _Tee(sys.__stderr__, handle)  # type: ignore[assignment]
    log(f"=== artifact: {ARTIFACT_LOG} ===")
    return ARTIFACT_LOG


def mint_tokens() -> None:
    password = require_prov_password()
    (LAB_DIR / "oob/outbox").mkdir(parents=True, exist_ok=True)
    (LAB_DIR / "oob/inbox").mkdir(parents=True, exist_ok=True)
    remote = r"""
set -euo pipefail
printf '%s\n' "$PROV_PW" > /tmp/prov-pw
step ca token researcher.lab --san researcher.lab --provisioner admin \
  --provisioner-password-file /tmp/prov-pw --not-after 1h > /tmp/token-researcher.txt
step ca token hospital-a.lab --san hospital-a.lab --provisioner admin \
  --provisioner-password-file /tmp/prov-pw --not-after 1h > /tmp/token-hospital-a.txt
step ca token hospital-b.lab --san hospital-b.lab --provisioner admin \
  --provisioner-password-file /tmp/prov-pw --not-after 1h > /tmp/token-hospital-b.txt
rm -f /tmp/prov-pw
wc -c /tmp/token-researcher.txt /tmp/token-hospital-a.txt /tmp/token-hospital-b.txt
"""
    docker_exec(
        CA_CONTAINER,
        "bash",
        "-lc",
        remote,
        user="step",
        env={"STEPPATH": "/home/step", "PROV_PW": password},
    )
    for name in ("token-researcher.txt", "token-hospital-a.txt", "token-hospital-b.txt"):
        docker_cp(f"{CA_CONTAINER}:/tmp/{name}", str(LAB_DIR / "oob/outbox" / name))
    size = (LAB_DIR / "oob/outbox/token-researcher.txt").stat().st_size
    if size < 100:
        die(f"token-researcher.txt empty/too small ({size})")

    docker_exec(R_CONTAINER, "mkdir", "-p", "/fbm-researcher/pki/inbox", user="root")
    docker_exec(A_CONTAINER, "mkdir", "-p", "/fbm-node/pki/inbox", user="root")
    docker_exec(B_CONTAINER, "mkdir", "-p", "/fbm-node/pki/inbox", user="root")
    docker_cp(
        str(LAB_DIR / "oob/outbox/token-researcher.txt"),
        f"{R_CONTAINER}:/fbm-researcher/pki/inbox/token-researcher.txt",
    )
    docker_cp(
        str(LAB_DIR / "oob/outbox/token-hospital-a.txt"),
        f"{A_CONTAINER}:/fbm-node/pki/inbox/token-hospital-a.txt",
    )
    docker_cp(
        str(LAB_DIR / "oob/outbox/token-hospital-b.txt"),
        f"{B_CONTAINER}:/fbm-node/pki/inbox/token-hospital-b.txt",
    )
    docker_exec(
        R_CONTAINER, "chown", "-R", "fedbiomed:fedbiomed", "/fbm-researcher/pki/inbox", user="root"
    )
    docker_exec(
        A_CONTAINER, "chown", "-R", "fedbiomed:fedbiomed", "/fbm-node/pki/inbox", user="root"
    )
    docker_exec(
        B_CONTAINER, "chown", "-R", "fedbiomed:fedbiomed", "/fbm-node/pki/inbox", user="root"
    )
    log("mint_tokens: OK")


def sync_fbm_tls_chain(container: str, crt: str, fbm_path: str) -> None:
    """Ensure etc/certs public PEM has leaf+Intermediate (FBM replace often strips chain)."""
    host_script = LAB_DIR / "scripts/00_oob/sync_tls_chain.py"
    remote = "/tmp/sync_tls_chain.py"
    docker_cp(str(host_script), f"{container}:{remote}")
    docker_exec(
        container,
        "python3",
        remote,
        env={"CRT": crt, "FBM_PATH": fbm_path},
    )


def enroll_role(role: str) -> None:
    specs = {
        "researcher": (
            R_CONTAINER,
            {
                "COMPONENT_NAME": "researcher.lab",
                "TOKEN_FILE": "/fbm-researcher/pki/inbox/token-researcher.txt",
                "CRT": "/fbm-researcher/pki/me.crt",
                "KEY": "/fbm-researcher/pki/me.key",
                "FBM_COMPONENT": "researcher",
                "FBM_PATH": "/fbm-researcher",
                "STEPPATH": "/fbm-researcher/step",
            },
        ),
        "hospital-a": (
            A_CONTAINER,
            {
                "COMPONENT_NAME": "hospital-a.lab",
                "TOKEN_FILE": "/fbm-node/pki/inbox/token-hospital-a.txt",
                "CRT": "/fbm-node/pki/me.crt",
                "KEY": "/fbm-node/pki/me.key",
                "FBM_COMPONENT": "node",
                "FBM_PATH": "/fbm-node",
                "STEPPATH": "/fbm-node/step",
            },
        ),
        "hospital-b": (
            B_CONTAINER,
            {
                "COMPONENT_NAME": "hospital-b.lab",
                "TOKEN_FILE": "/fbm-node/pki/inbox/token-hospital-b.txt",
                "CRT": "/fbm-node/pki/me.crt",
                "KEY": "/fbm-node/pki/me.key",
                "FBM_COMPONENT": "node",
                "FBM_PATH": "/fbm-node",
                "STEPPATH": "/fbm-node/step",
            },
        ),
    }
    if role not in specs:
        die(f"enroll_role: unknown {role}")
    container, extra = specs[role]
    env = {
        "FINGERPRINT": ca_fingerprint(),
        "CA_URL": "https://ca.lab:9000",
        **extra,
    }
    # Prefer host copy of enroll (includes sync_tls_chain); image may be stale
    host_enroll = LAB_DIR / "scripts/00_oob/enroll.py"
    host_sync = LAB_DIR / "scripts/00_oob/sync_tls_chain.py"
    docker_cp(str(host_enroll), f"{container}:/tmp/enroll.py")
    docker_cp(str(host_sync), f"{container}:/tmp/sync_tls_chain.py")
    docker_cp(str(host_sync), f"{container}:/opt/fedlab/scripts/00_oob/sync_tls_chain.py")
    # enroll.py looks for sync beside itself → use /tmp with patched relative path:
    # call enroll from image path but sync via host helper after
    docker_exec(container, "python3", "/opt/fedlab/scripts/00_oob/enroll.py", env=env)
    sync_fbm_tls_chain(container, extra["CRT"], extra["FBM_PATH"])


def enroll(role: str) -> None:
    enroll_role(role)


def enroll_all() -> None:
    enroll_role("researcher")
    enroll_role("hospital-a")
    enroll_role("hospital-b")


def push_all() -> None:
    for container in (R_CONTAINER, A_CONTAINER, B_CONTAINER):
        docker_exec(container, "python3", "/opt/fedlab/scripts/10_contact_renew/cert_push.py")


def _node_pm_up(container: str) -> bool:
    top = run(["docker", "top", container], check=False, capture=True)
    return top.returncode == 0 and "node_pm" in (top.stdout or "")


def repair_node_tinydb(container: str) -> None:
    """Salvage TinyDB if concurrent writes concatenated JSON (Extra data)."""
    script = r"""
import json, glob, os
from pathlib import Path
paths = glob.glob("/fbm-node/var/db_NODE_*.json")
for path in paths:
    p = Path(path)
    raw = p.read_text()
    try:
        json.loads(raw)
        continue
    except json.JSONDecodeError as e:
        print(f"repair_tinydb: {p.name}: {e}", flush=True)
    obj, idx = json.JSONDecoder().raw_decode(raw)
    bak = p.with_suffix(p.suffix + ".corrupt.bak")
    bak.write_text(raw)
    for table in ("NodeProcessState", "NodeConnectionState"):
        if table in obj:
            obj[table] = {}
    p.write_text(json.dumps(obj))
    json.loads(p.read_text())
    print(f"repair_tinydb: rewrote {p.name} (kept first object, dropped process/connection state)", flush=True)
"""
    docker_exec(container, "python3", "-c", script)


def ensure_nodes_gpu(containers: Sequence[str] | None = None) -> None:
    for container in containers or (A_CONTAINER, B_CONTAINER):
        if _node_pm_up(container):
            log(f"ensure_nodes_gpu: node_pm already up on {container}")
            continue
        repair_node_tinydb(container)
        log(f"ensure_nodes_gpu: starting node on {container}")
        docker_exec(
            container,
            "bash",
            "-lc",
            "fedbiomed node -p /fbm-node start ${FBM_NODE_START_OPTIONS:-}",
            detach=True,
        )
        for _ in range(15):
            time.sleep(2)
            if _node_pm_up(container):
                log(f"ensure_nodes_gpu: node_pm up on {container}")
                break
        else:
            die(f"ensure_nodes_gpu: node_pm failed to start on {container}")


def restart_nodes() -> None:
    """Reload node TLS after certificate replace. Avoid ``node restart`` — the CLI can block forever."""
    for container in (A_CONTAINER, B_CONTAINER):
        log(f"restart_nodes: stop+start {container}")
        docker_exec(
            container, "fedbiomed", "node", "-p", "/fbm-node", "stop", check=False
        )
        time.sleep(2)
        repair_node_tinydb(container)
        docker_exec(
            container,
            "bash",
            "-lc",
            "fedbiomed node -p /fbm-node start ${FBM_NODE_START_OPTIONS:-}",
            detach=True,
        )
    time.sleep(5)
    ensure_nodes_gpu()


def _grep_id(container: str, config_path: str) -> str:
    result = docker_exec(
        container,
        "bash",
        "-lc",
        f"grep -E '^id\\s*=' {config_path} | head -1 | cut -d= -f2 | tr -d '[:space:]'",
        capture=True,
    )
    return (result.stdout or "").strip()


def read_node_id(container: str) -> str:
    return _grep_id(container, "/fbm-node/etc/config.ini")


def read_researcher_id() -> str:
    return _grep_id(R_CONTAINER, "/fbm-researcher/etc/config.ini")


def export_node_ids() -> tuple[str, str]:
    node_a = read_node_id(A_CONTAINER)
    node_b = read_node_id(B_CONTAINER)
    os.environ["FEDLAB_NODE_A"] = node_a
    os.environ["FEDLAB_NODE_B"] = node_b
    log(f"export_node_ids: A={node_a} B={node_b}")
    return node_a, node_b


def short_train(contact_renew: str = "0", skip: str = "0") -> None:
    """Run 1×1 MNIST. If contact_renew and not skip: host preflight R+A+B, restart nodes, then train without in-job renew."""
    want_contact = str(contact_renew).strip().lower() in {"1", "true", "yes", "on"}
    skip_contact = str(skip).strip().lower() in {"1", "true", "yes", "on"}
    if want_contact and not skip_contact:
        log("short_train: contact preflight on R/A/B then restart_nodes (train without mid-job renew)")
        contact_preflight(R_CONTAINER)
        contact_preflight(A_CONTAINER)
        contact_preflight(B_CONTAINER)
        restart_nodes()
        # Train must not renew again inside run_mnist (E3a split / avoid stale node_pm).
        contact_renew = "0"
        skip = "0"
    node_a, node_b = export_node_ids()
    env = {
        "FEDLAB_CONTACT_RENEW": contact_renew,
        "FEDLAB_SKIP_CONTACT_RENEW": skip,
        "FEDLAB_MNIST_USE_GPU": "1",
        "FEDLAB_MNIST_EPOCHS": "1",
        "FEDLAB_MNIST_ROUNDS": "1",
        "FEDLAB_NODE_A": node_a,
        "FEDLAB_NODE_B": node_b,
    }
    if not gpu_enabled():
        # CPU: cap the round at a few batches so a short train stays short.
        env["FEDLAB_MNIST_USE_GPU"] = "0"
        env["FEDLAB_MNIST_NUM_UPDATES"] = os.environ.get("FEDLAB_CPU_NUM_UPDATES", "100")
        log(f"short_train: no GPU — CPU with num_updates={env['FEDLAB_MNIST_NUM_UPDATES']}")
    docker_cp(str(LAB_DIR / "researcher/run_mnist.py"), f"{R_CONTAINER}:/tmp/run_mnist.py")
    docker_exec(R_CONTAINER, "python", "/tmp/run_mnist.py", env=env)


def stop_researcher_jobs() -> None:
    """Kill leftover run_mnist.py inside the researcher (the image has no pkill)."""
    docker_exec(
        R_CONTAINER,
        "sh",
        "-c",
        'for d in /proc/[0-9]*; do grep -qa "/tmp/run_mnis[t]" "$d/cmdline" 2>/dev/null '
        '&& kill "${d#/proc/}"; done; true',
        user="root",
        check=False,
    )


def long_train_skip_renew(stall_s: int | None = None) -> dict[str, float | bool]:
    """E2c: GPU long job past leaf TTL (~15m). Default 32 epochs × 8 rounds ≈ 18m per hospital.

    Streams the researcher output and stops the job when it prints nothing for
    E2C_STALL_MIN minutes (default 5): after expiry, B's TRAIN request gets no
    answer and the researcher would wait forever. Returns when A and B finished
    (epoch seconds) and whether the job was stopped as stalled.
    """
    if not gpu_enabled():
        die("E2c needs a GPU (a CPU run would take hours); it is optional, skip it")
    if stall_s is None:
        stall_s = int(float(os.environ.get("E2C_STALL_MIN", "5")) * 60)
    node_a, node_b = export_node_ids()
    epochs = os.environ.get("E2C_EPOCHS", "32")
    rounds = os.environ.get("E2C_ROUNDS", "8")
    docker_cp(str(LAB_DIR / "researcher/run_mnist.py"), f"{R_CONTAINER}:/tmp/run_mnist.py")
    env = {
        "FEDLAB_SKIP_CONTACT_RENEW": "1",
        "FEDLAB_CONTACT_RENEW": "1",
        "FEDLAB_MNIST_USE_GPU": "1",
        "FEDLAB_MNIST_EPOCHS": epochs,
        "FEDLAB_MNIST_ROUNDS": rounds,
        "FEDLAB_NODE_A": node_a,
        "FEDLAB_NODE_B": node_b,
    }
    cmd = ["docker", "exec", "-u", "fedbiomed"]
    for key, value in env.items():
        cmd += ["-e", f"{key}={value}"]
    cmd += [R_CONTAINER, "python", "/tmp/run_mnist.py"]
    print("+", " ".join(cmd), flush=True)

    result: dict[str, float | bool] = {"a_finished": 0.0, "b_finished": 0.0, "stalled": False}
    last_output = [time.time()]

    def reader(stream) -> None:
        for line in stream:
            sys.stdout.write(line)
            sys.stdout.flush()
            last_output[0] = time.time()
            if "=== Finished Hospital_A" in line:
                result["a_finished"] = time.time()
            elif "=== Finished Hospital_B" in line:
                result["b_finished"] = time.time()

    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    thread = threading.Thread(target=reader, args=(proc.stdout,), daemon=True)
    thread.start()
    while proc.poll() is None:
        if time.time() - last_output[0] > stall_s:
            log(f"long_train_skip_renew: no output for {stall_s}s — stopping the job (stalled)")
            result["stalled"] = True
            proc.kill()
            stop_researcher_jobs()
            break
        time.sleep(5)
    proc.wait()
    thread.join(timeout=5)
    return result


def leaf_dates(container: str, crt: str) -> None:
    log(f"--- dates {container} {crt} ---")
    docker_exec(
        container,
        "openssl",
        "x509",
        "-in",
        crt,
        "-noout",
        "-dates",
        "-fingerprint",
        "-sha256",
    )


def renew_replace_role(role: str) -> None:
    if role == "researcher":
        docker_exec(
            R_CONTAINER,
            "step",
            "ca",
            "renew",
            "/fbm-researcher/pki/me.crt",
            "/fbm-researcher/pki/me.key",
            "--force",
            env={"STEPPATH": "/fbm-researcher/step"},
        )
        docker_exec(
            R_CONTAINER,
            "fedbiomed",
            "researcher",
            "-p",
            "/fbm-researcher",
            "certificate",
            "replace",
            "--force",
            "--public-key",
            "/fbm-researcher/pki/me.crt",
            "--private-key",
            "/fbm-researcher/pki/me.key",
        )
        sync_fbm_tls_chain(
            R_CONTAINER, "/fbm-researcher/pki/me.crt", "/fbm-researcher"
        )
    elif role == "hospital-a":
        docker_exec(
            A_CONTAINER,
            "step",
            "ca",
            "renew",
            "/fbm-node/pki/me.crt",
            "/fbm-node/pki/me.key",
            "--force",
            env={"STEPPATH": "/fbm-node/step"},
        )
        docker_exec(
            A_CONTAINER,
            "fedbiomed",
            "node",
            "-p",
            "/fbm-node",
            "certificate",
            "replace",
            "--force",
            "--public-key",
            "/fbm-node/pki/me.crt",
            "--private-key",
            "/fbm-node/pki/me.key",
        )
        sync_fbm_tls_chain(A_CONTAINER, "/fbm-node/pki/me.crt", "/fbm-node")
    elif role == "hospital-b":
        docker_exec(
            B_CONTAINER,
            "step",
            "ca",
            "renew",
            "/fbm-node/pki/me.crt",
            "/fbm-node/pki/me.key",
            "--force",
            env={"STEPPATH": "/fbm-node/step"},
        )
        docker_exec(
            B_CONTAINER,
            "fedbiomed",
            "node",
            "-p",
            "/fbm-node",
            "certificate",
            "replace",
            "--force",
            "--public-key",
            "/fbm-node/pki/me.crt",
            "--private-key",
            "/fbm-node/pki/me.key",
        )
        sync_fbm_tls_chain(B_CONTAINER, "/fbm-node/pki/me.crt", "/fbm-node")
    else:
        die(f"renew_replace_role: unknown {role}")


def renew_replace_all() -> None:
    renew_replace_role("researcher")
    renew_replace_role("hospital-a")
    renew_replace_role("hospital-b")


def renew_expect_fail(container: str, step_path: str, crt: str, key: str) -> None:
    log(f"renew_expect_fail: expecting failure on {container}")
    result = docker_exec(
        container,
        "step",
        "ca",
        "renew",
        crt,
        key,
        "--force",
        env={"STEPPATH": step_path},
        check=False,
    )
    if result.returncode == 0:
        die(f"renew_expect_fail: renew unexpectedly succeeded on {container}")
    log(f"renew_expect_fail: got expected failure on {container}")


def openssl_epoch(container: str, crt: str, which: str) -> int:
    flag = "-startdate" if which == "notBefore" else "-enddate"
    result = docker_exec(
        container, "openssl", "x509", "-in", crt, "-noout", flag, capture=True
    )
    raw = (result.stdout or "").strip()
    if "=" in raw:
        raw = raw.split("=", 1)[1].strip()
    raw = " ".join(raw.replace("GMT", "").replace("UTC", "").split())
    # OpenSSL: "Dec  4 14:14:53 2026"
    dt = datetime.strptime(raw, "%b %d %H:%M:%S %Y").replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def wait_until_half_life(
    container: str = R_CONTAINER, crt: str = "/fbm-researcher/pki/me.crt"
) -> None:
    not_before = openssl_epoch(container, crt, "notBefore")
    not_after = openssl_epoch(container, crt, "notAfter")
    mid = not_before + (not_after - not_before) // 2
    now = int(time.time())
    if now >= mid:
        log("wait_until_half_life: already past T/2")
        return
    sleep_s = mid - now + 2
    log(f"wait_until_half_life: sleeping {sleep_s}s until T/2")
    time.sleep(sleep_s)


def wait_until_expired(container: str, crt: str, margin: int = 60) -> None:
    override = os.environ.get("NOT_AFTER_EPOCH", "").strip()
    not_after = int(override) if override else openssl_epoch(container, crt, "notAfter")
    wait_until_epoch_expired(not_after, margin)


def wait_until_epoch_expired(not_after: int, margin: int | None = None) -> None:
    if margin is None:
        margin = int(os.environ.get("FEDLAB_EXPIRY_MARGIN", "60"))
    now = int(time.time())
    if now > not_after + margin:
        log(f"wait_until_epoch_expired: already past epoch+{margin}")
        return
    sleep_s = not_after + margin - now
    log(f"wait_until_epoch_expired: sleeping {sleep_s}s (margin={margin})")
    time.sleep(sleep_s)


def renew_past_half_life(roles: Sequence[str]) -> list[str]:
    """Renew + replace each role whose leaf is past T/2 (still valid). Returns renewed roles."""
    paths = {
        "researcher": (R_CONTAINER, "/fbm-researcher/pki/me.crt"),
        "hospital-a": (A_CONTAINER, "/fbm-node/pki/me.crt"),
        "hospital-b": (B_CONTAINER, "/fbm-node/pki/me.crt"),
    }
    renewed = []
    for role in roles:
        container, crt = paths[role]
        not_before = openssl_epoch(container, crt, "notBefore")
        not_after = openssl_epoch(container, crt, "notAfter")
        if time.time() >= not_before + (not_after - not_before) // 2:
            log(f"renew_past_half_life: {role} past T/2 — renewing")
            renew_replace_role(role)
            renewed.append(role)
    if renewed:
        compose("restart", *renewed)
        time.sleep(8)
        # Only the restarted nodes: an offline peer (E5a) stays stopped.
        nodes = [paths[r][0] for r in renewed if r != "researcher"]
        if nodes:
            ensure_nodes_gpu(nodes)
    return renewed


def wait_expired_keep_alive(not_after: int, roles: Sequence[str]) -> None:
    """Wait until not_after + margin while the online roles renew at T/2
    (an offline peer expires; the others keep living)."""
    margin = int(os.environ.get("FEDLAB_EXPIRY_MARGIN", "60"))
    target = not_after + margin
    log(f"wait_expired_keep_alive: until epoch {target}; keeping {', '.join(roles)} alive")
    while time.time() < target:
        renew_past_half_life(roles)
        time.sleep(max(1, min(15, target - time.time())))
    renew_past_half_life(roles)


def set_ca_tls_duration(duration: str) -> None:
    """Patch step-ca claims default/max TLS duration and restart CA (lab only)."""
    log(f"set_ca_tls_duration: {duration}")
    # smallstep image has jq, not python
    docker_exec(
        CA_CONTAINER,
        "sh",
        "-c",
        (
            "tmp=$(mktemp) && jq "
            f"--arg d {duration!r} "
            "'.authority.claims.maxTLSCertDuration=$d "
            "| .authority.claims.defaultTLSCertDuration=$d' "
            "/home/step/config/ca.json > \"$tmp\" && "
            "mv \"$tmp\" /home/step/config/ca.json && "
            "jq '.authority.claims' /home/step/config/ca.json"
        ),
        user="step",
    )
    compose("restart", "ca")
    time.sleep(4)


def contact_preflight(container: str) -> None:
    docker_exec(
        container,
        "python3",
        "/opt/fedlab/scripts/10_contact_renew/contact_renew_preflight.py",
    )


def deploy_contact_renew_scripts() -> None:
    """Copy host scripts into running containers (images may lag the git tree)."""
    host_ingest = LAB_DIR / "scripts/10_contact_renew/cert_ingest_server.py"
    host_preflight = LAB_DIR / "scripts/10_contact_renew/contact_renew_preflight.py"
    host_push = LAB_DIR / "scripts/10_contact_renew/cert_push.py"
    host_sync = LAB_DIR / "scripts/00_oob/sync_tls_chain.py"
    remote10 = "/opt/fedlab/scripts/10_contact_renew"
    remote00 = "/opt/fedlab/scripts/00_oob"
    for container in (R_CONTAINER, A_CONTAINER, B_CONTAINER):
        docker_cp(str(host_ingest), f"{container}:{remote10}/cert_ingest_server.py")
        docker_cp(str(host_preflight), f"{container}:{remote10}/contact_renew_preflight.py")
        docker_cp(str(host_push), f"{container}:{remote10}/cert_push.py")
        docker_cp(str(host_sync), f"{container}:{remote00}/sync_tls_chain.py")
    log("deploy_contact_renew_scripts: copied; restarting R/A/B to reload ingest")
    compose("restart", "researcher", "hospital-a", "hospital-b")
    time.sleep(10)
    wait_components_ready()


def reset_fbm_volumes_keep_ca() -> None:
    if os.environ.get("RESET_LAB_I_MEAN_IT") != "1":
        die("refusing reset: set RESET_LAB_I_MEAN_IT=1")
    log("reset_fbm_volumes_keep_ca: down + rm R/A/B volumes (keep CA)")
    compose("down")
    run(
        [
            "docker",
            "volume",
            "rm",
            "fedlab_cu-researcher",
            "fedlab_cu-hospital-a",
            "fedlab_cu-hospital-b",
        ],
        check=False,
    )
    compose("up", "-d")
    log("reset: waiting for containers...")
    time.sleep(12)
    compose("ps")


def oob_register_native() -> None:
    rid = read_researcher_id()
    aid = read_node_id(A_CONTAINER)
    bid = read_node_id(B_CONTAINER)
    (LAB_DIR / "oob/outbox").mkdir(parents=True, exist_ok=True)
    (LAB_DIR / "oob/inbox").mkdir(parents=True, exist_ok=True)

    def first_cert(container: str, glob_path: str) -> str:
        result = docker_exec(
            container,
            "bash",
            "-lc",
            f"ls {glob_path} 2>/dev/null | head -1",
            capture=True,
        )
        path = (result.stdout or "").strip()
        if not path:
            die(f"oob_register_native: missing cert under {glob_path} on {container}")
        return path

    r_cert = first_cert(R_CONTAINER, "/fbm-researcher/etc/certs/*certificate*.pem")
    a_cert = first_cert(A_CONTAINER, "/fbm-node/etc/certs/*certificate*.pem")
    b_cert = first_cert(B_CONTAINER, "/fbm-node/etc/certs/*certificate*.pem")

    docker_cp(f"{R_CONTAINER}:{r_cert}", str(LAB_DIR / "oob/outbox/researcher-public.pem"))
    docker_cp(f"{A_CONTAINER}:{a_cert}", str(LAB_DIR / "oob/outbox/hospital-a-public.pem"))
    docker_cp(f"{B_CONTAINER}:{b_cert}", str(LAB_DIR / "oob/outbox/hospital-b-public.pem"))

    docker_exec(A_CONTAINER, "mkdir", "-p", "/fbm-node/pki/inbox", user="root")
    docker_exec(B_CONTAINER, "mkdir", "-p", "/fbm-node/pki/inbox", user="root")
    docker_exec(R_CONTAINER, "mkdir", "-p", "/fbm-researcher/pki/inbox", user="root")
    docker_cp(
        str(LAB_DIR / "oob/outbox/researcher-public.pem"),
        f"{A_CONTAINER}:/fbm-node/pki/inbox/researcher-public.pem",
    )
    docker_cp(
        str(LAB_DIR / "oob/outbox/researcher-public.pem"),
        f"{B_CONTAINER}:/fbm-node/pki/inbox/researcher-public.pem",
    )
    docker_cp(
        str(LAB_DIR / "oob/outbox/hospital-a-public.pem"),
        f"{R_CONTAINER}:/fbm-researcher/pki/inbox/hospital-a-public.pem",
    )
    docker_cp(
        str(LAB_DIR / "oob/outbox/hospital-b-public.pem"),
        f"{R_CONTAINER}:/fbm-researcher/pki/inbox/hospital-b-public.pem",
    )
    docker_exec(A_CONTAINER, "chown", "-R", "fedbiomed:fedbiomed", "/fbm-node/pki", user="root")
    docker_exec(B_CONTAINER, "chown", "-R", "fedbiomed:fedbiomed", "/fbm-node/pki", user="root")
    docker_exec(
        R_CONTAINER, "chown", "-R", "fedbiomed:fedbiomed", "/fbm-researcher/pki", user="root"
    )

    docker_exec(
        A_CONTAINER,
        "python3",
        "/opt/fedlab/scripts/00_oob/register.py",
        "upsert",
        "/fbm-node/pki/inbox/researcher-public.pem",
        rid,
        env={"FBM_COMPONENT": "node", "FBM_PATH": "/fbm-node"},
    )
    docker_exec(
        B_CONTAINER,
        "python3",
        "/opt/fedlab/scripts/00_oob/register.py",
        "upsert",
        "/fbm-node/pki/inbox/researcher-public.pem",
        rid,
        env={"FBM_COMPONENT": "node", "FBM_PATH": "/fbm-node"},
    )
    docker_exec(
        R_CONTAINER,
        "python3",
        "/opt/fedlab/scripts/00_oob/register.py",
        "upsert",
        "/fbm-researcher/pki/inbox/hospital-a-public.pem",
        aid,
        env={"FBM_COMPONENT": "researcher", "FBM_PATH": "/fbm-researcher"},
    )
    docker_exec(
        R_CONTAINER,
        "python3",
        "/opt/fedlab/scripts/00_oob/register.py",
        "upsert",
        "/fbm-researcher/pki/inbox/hospital-b-public.pem",
        bid,
        env={"FBM_COMPONENT": "researcher", "FBM_PATH": "/fbm-researcher"},
    )
    log(f"oob_register_native: registered R↔A/B (ids {rid} / {aid} / {bid})")


def container_started_at(container: str) -> str:
    result = run(
        ["docker", "inspect", "-f", "{{.State.StartedAt}}", container],
        capture=True,
    )
    return (result.stdout or "").strip()


def enable_mutual_auth() -> None:
    for container, path in (
        (R_CONTAINER, "/fbm-researcher/etc/config.ini"),
        (A_CONTAINER, "/fbm-node/etc/config.ini"),
        (B_CONTAINER, "/fbm-node/etc/config.ini"),
    ):
        docker_exec(
            container,
            "bash",
            "-lc",
            f"sed -i 's/^mutual_authentication.*/mutual_authentication = True/' {path}",
        )
    log("enable_mutual_auth: set True on R/A/B")


def generate_researcher_san() -> None:
    docker_exec(
        R_CONTAINER,
        "fedbiomed",
        "researcher",
        "-p",
        "/fbm-researcher",
        "certificate",
        "generate",
        "--san",
        "researcher.lab",
        "--force",
    )


def restart_components() -> None:
    compose("restart", "researcher", "hospital-a", "hospital-b")
    time.sleep(10)
    compose("ps")


def set_node_display_names(
    name_a: str = "Hospital A",
    name_b: str = "Hospital B",
) -> None:
    """Set human-readable node names in config.ini (not the NODE_uuid id)."""

    def _set(container: str, name: str) -> None:
        script = (
            "from fedbiomed.node.config import NodeConfig\n"
            "c = NodeConfig('/fbm-node')\n"
            f"c.set('default', 'name', {name!r})\n"
            "c.write()\n"
            "print(c.get('default', 'name'), flush=True)\n"
        )
        docker_exec(container, "python3", "-c", script)

    _set(A_CONTAINER, name_a)
    _set(B_CONTAINER, name_b)
    log(f"set_node_display_names: A={name_a!r} B={name_b!r}")


def wait_components_ready(timeout_rounds: int = 30) -> None:
    for _ in range(timeout_rounds):
        ok_r = docker_exec(
            R_CONTAINER, "test", "-f", "/fbm-researcher/etc/config.ini", check=False
        ).returncode
        ok_a = docker_exec(
            A_CONTAINER, "test", "-f", "/fbm-node/etc/config.ini", check=False
        ).returncode
        ok_b = docker_exec(
            B_CONTAINER, "test", "-f", "/fbm-node/etc/config.ini", check=False
        ).returncode
        if ok_r == 0 and ok_a == 0 and ok_b == 0:
            log("wait_components_ready: config.ini present on R/A/B")
            return
        time.sleep(2)
    die("wait_components_ready: timed out")


def request_training_plan() -> None:
    """Send MnistTrainingPlan approval requests to nodes (researcher-side)."""
    ensure_nodes_gpu()
    docker_cp(str(LAB_DIR / "researcher/run_mnist.py"), f"{R_CONTAINER}:/tmp/run_mnist.py")
    docker_cp(
        str(LAB_DIR / "researcher/send_plan_for_approval.py"),
        f"{R_CONTAINER}:/tmp/send_plan_for_approval.py",
    )
    log("request_training_plan: sending ApprovalRequest via researcher")
    # Fed-BioMed gRPC often SIGSEGV (139) on interpreter teardown after a successful send.
    result = docker_exec(
        R_CONTAINER,
        "python",
        "/tmp/send_plan_for_approval.py",
        check=False,
        capture=True,
    )
    out = (result.stdout or "") + (result.stderr or "")
    if result.returncode not in (0, 139, -11):
        print(out, end="", flush=True)
        die(f"request_training_plan: send failed (exit {result.returncode})")
    if "approve request result:" not in out and result.returncode != 0:
        print(out, end="", flush=True)
        die("request_training_plan: no approve result before non-zero exit")
    print(out, end="", flush=True)
    if result.returncode in (139, -11):
        log("request_training_plan: ignoring gRPC teardown SIGSEGV (139) after successful send")
    log(
        "request_training_plan: done — approve in GUI "
        "(127.0.0.1:18485 / 18486) OR: python3 scripts/host/approve_training_plan.py"
    )


def approve_training_plans() -> None:
    """Non-interactive approve of Pending plans on hospital-a and hospital-b."""
    host_script = LAB_DIR / "scripts/90_ops/approve_pending_training_plans.py"
    remote = "/tmp/approve_pending_training_plans.py"
    for container in (A_CONTAINER, B_CONTAINER):
        log(f"approve_training_plans: {container}")
        docker_cp(str(host_script), f"{container}:{remote}")
        docker_exec(container, "python3", remote, env={"FBM_PATH": "/fbm-node"})
    log("approve_training_plans: done on A and B")
