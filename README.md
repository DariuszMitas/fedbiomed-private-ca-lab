# How does Fed-BioMed 6.5.1 behave when node and researcher certificates come from a private CA with short lifetimes, and what would need to change to make this operable across hospitals?

[![CI](https://github.com/DariuszMitas/fedbiomed-private-ca-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/DariuszMitas/fedbiomed-private-ca-lab/actions/workflows/ci.yml)

This repository is a **lab**, not a production deployment. It runs as one Docker Compose project (`fedlab_cu`) on one host and documents certificate pinning, short-lived enrollment with step-ca, and renewal costs.

Every finding is backed by logs.

Scope and limits are in [`docs/limitations.md`](docs/limitations.md). Findings: [`docs/findings.md`](docs/findings.md). Experiment recipes: [`docs/procedures/host-runners.md`](docs/procedures/host-runners.md).

## Quick start (fresh clone)

Requirements: Linux x86_64, Docker Engine 25+ with Compose v2, Python 3.9+, about 40 GB free disk (the Fed-BioMed images are about 19 GB each), internet access for image pulls and the MNIST download. GPU is optional: an NVIDIA GPU with the `nvidia` Docker runtime is used automatically; without it the lab runs on CPU with shorter training rounds.

```bash
git clone https://github.com/DariuszMitas/fedbiomed-private-ca-lab.git && cd fedbiomed-private-ca-lab
make up      # python3 scripts/host/start_lab.py
make smoke   # SMOKE_RESET=1 FEDLAB_FAST=1 python3 scripts/host/run_all_smoke.py
```

`make tour` is a shorter run (Model A mTLS, plan approval, one short training) that skips the waits for certificate expiry. `make help` lists all targets. Without `make`, run the commands in the comments.

On the first start `start_lab.py` writes a random provisioner password to `secrets/password` (gitignored). The other scripts read it from there; there is nothing to export.

`start_lab.py` builds the images, starts the four containers, lets step-ca initialize itself on its empty volume, sets the leaf lifetime to 15 minutes and prints the root CA fingerprint. Each clone gets its own CA root, and the host scripts read the fingerprint from the CA container. The smoke run chains E1, E2, E2b, E2d, E3a, E5a and E5b and ends with `smoke: finished`. Step-by-step recipes: [`docs/procedures/host-runners.md`](docs/procedures/host-runners.md).

Force the GPU choice with `FEDLAB_GPU=1` or `FEDLAB_GPU=0`. E2c (long training across expiry) needs a GPU and is not part of the smoke run.

Measured on the development host from a fresh clone (2026-12-04, images already downloaded): `start_lab.py` 10 s; smoke run 21.5 min with an RTX 4090, 35 min with `FEDLAB_GPU=0`. Most of the smoke time is waiting for 5-minute certificates to expire (E5a, E5b). A first run also downloads the images (about 40 GB).

E6 (what an approved training plan can do on a node) is a separate run of a few minutes, best right after the smoke run while the leaves are fresh:

```bash
python3 scripts/host/exp_e6_plan_probe.py
```

If the leaves have already expired, E6 stops and asks for `python3 scripts/host/exp_e2b_cold_enroll.py` first. It restores the network and deletes its probe plan when it ends.

## Demo

![make tour: Model A mTLS enrollment, plan approval, one short training on each hospital](docs/demo/tour.gif)

`make tour` on a GPU host (86 s of terminal output, played at 2x): Model A mTLS enrollment, plan approval, one short training on each hospital. The original recording is [`docs/demo/tour.cast`](docs/demo/tour.cast) (`pip install asciinema && asciinema play docs/demo/tour.cast`). The plain-text output is in [`docs/demo/tour.txt`](docs/demo/tour.txt).

## CI (GitHub Actions)

Every push runs three jobs on GitHub-hosted runners (no GPU, a few minutes in total; results in the repository's Actions tab):

- Lint and compose files: `ruff check .` (syntax errors, undefined names, unused imports) and `docker compose config` for the CPU and GPU compose variants.
- Unit tests of the port 50052 checks ([`tests/test_cert_ingest_server.py`](tests/test_cert_ingest_server.py)). They start the real server class with throwaway certificates: a peer cannot post another node's certificate or reuse another node's id, and a client without a lab certificate cannot connect. Run against the server as it was before the fix, 8 of the 14 tests fail.
- PKI smoke ([`scripts/ci/pki_smoke.sh`](scripts/ci/pki_smoke.sh)): step-ca 0.30.2 initialises itself, a one-time token gives a leaf, the token cannot be used twice, renew works while the leaf is valid and is refused after it expired (1-minute leaves).

The Fed-BioMed smoke needs about 40 GB of images and stays on a lab host. The same checks locally:

```bash
pip install -r tests/requirements.txt ruff==0.17.6
ruff check . && python -m pytest tests && bash scripts/ci/pki_smoke.sh
```

## Architecture (summary)

Four services on one bridge network `fedlab_cu-net` (not `internal`, because MNIST is downloaded at runtime):

| Service | Role |
|---|---|
| `fedlab_cu-ca` | step-ca (CA operator) |
| `fedlab_cu-researcher` | Fed-BioMed researcher; Jupyter `127.0.0.1:18484` |
| `fedlab_cu-hospital-a` | Fed-BioMed node; GUI `127.0.0.1:18485` |
| `fedlab_cu-hospital-b` | Fed-BioMed node; GUI `127.0.0.1:18486` |

DNS aliases inside the network: `researcher.lab`, `ca.lab`, `hospital-a.lab`, `hospital-b.lab`. Site-to-site network isolation is out of scope (single bridge).

## Manual stages (optional)

Lab logic scripts are **Python 3** under `scripts/` (including host orchestration in `scripts/host/`) and `docker/start_with_renewal.py`. After `start_lab.py`, from the repository root:

```bash
# Stage 2: node status
docker exec -u fedbiomed fedlab_cu-hospital-a fedbiomed node -p /fbm-node status
docker exec -u fedbiomed fedlab_cu-hospital-b fedbiomed node -p /fbm-node status
# Stage 3: MNIST
docker cp researcher/run_mnist.py fedlab_cu-researcher:/tmp/run_mnist.py
docker exec -u fedbiomed fedlab_cu-researcher python /tmp/run_mnist.py
# collect logs (host)
python3 scripts/90_ops/collect_logs.py stage2-node-status
```

Reports live under `docs/reports/`. Experiments **E1, E2, E2b–E3a, E5a/E5b, E6** and findings: see `docs/findings.md`.

### Host runners (one recipe = one experiment)

Prefer `python3 scripts/host/exp_*.py` from the repository root. `_lib.py` is **imported**, not run. Full table + helper legend: [`docs/procedures/host-runners.md`](docs/procedures/host-runners.md).

```bash
# From the repository root, after start_lab.py.
# The provisioner password is read from secrets/password. Full recipes: docs/procedures/host-runners.md
RESET_LAB_I_MEAN_IT=1 python3 scripts/host/reset_lab_baseline.py
python3 scripts/host/exp_e1_native_mtls.py
python3 scripts/host/request_training_plan.py
python3 scripts/host/approve_training_plan.py   # or GUI :18485 / :18486
FEDLAB_CONTACT_RENEW=0 python3 scripts/host/run_short_train.py
python3 scripts/host/exp_e2_ca_enroll.py
FEDLAB_CONTACT_RENEW=1 python3 scripts/host/run_short_train.py
```

### Script layout

| Directory | Role |
|---|---|
| `scripts/host/` | Host orchestration (Python): `start_lab.py`, reset, mint, plan request/approve, `exp_e*.py`, smoke |
| `scripts/00_oob/` | Cold start: enroll, OOB handover, certificate register |
| `scripts/10_contact_renew/` | T/2 preflight, HTTPS mTLS peer-cert push/receive (port 50052) |
| `scripts/20_background/` | Optional `step ca renew --daemon` + hook (off when contact-renew is on) |
| `scripts/90_ops/` | Log collection, plan approval helpers (lab shortcuts) |
| `scripts/ci/` | PKI smoke used by CI (`pki_smoke.sh`) |
| `tests/` | Unit tests run by CI |

### Disclosure — management port 50052 (contact renew)

Federated training uses port **50051** (Fed-BioMed gRPC with mutual TLS). Separately, after a leaf renew the peer still needs the **new public certificate** so it can run `certificate register`. Fed-BioMed has no training-RPC for that; historically the lab used `docker cp` (OOB).

Port **50052** is a lab-only HTTPS service that accepts `POST /v1/peer-cert` with JSON `{component_id, pem}` and then runs that register CLI. It is **not** a second certificate authority and **not** a second identity. The server and the client authenticate with the **same** leaf files already used for gRPC: Compose env `CRT` / `KEY` (`…/pki/me.crt`, `…/pki/me.key`). The trust anchor is the lab root CA from `step ca bootstrap` under `STEPPATH` (`…/step/certs/root_ca.crt`).

A valid lab certificate alone is not enough to change a registration. Before it runs `certificate register`, the server checks two things:
- the posted PEM must be the same certificate the client presented in the TLS handshake, so a peer can push only its own certificate;
- the first push for a `component_id` binds that id to the client's DNS name (`hospital-a.lab`, …) in `$FBM_PATH/pki/peer-bindings.json`. A later push for the same id from another name gets HTTP 403.

The binding is trust on first use. A production design would read the component id from the certificate itself (see findings).

Sequence diagram of the whole renew-and-push path: [`docs/architecture.md`](docs/architecture.md#contact-renew-sequence-t2-port-50052).

Mechanically: `scripts/10_contact_renew/cert_ingest_server.py` builds an `ssl.SSLContext` with `CERT_REQUIRED`, loads local CRT/KEY as the server certificate, and verifies client certs against that root CA. `cert_push.py` is the client: it presents the same CRT/KEY as the client certificate when calling peer URLs from `PEER_CERT_URLS`. `docker/start_with_renewal.py` starts the ingest process when `FEDLAB_CONTACT_RENEW=1`. The port is **not** published to the host — only `fedlab_cu-net`.

Why not reuse 50051? Upstream has no “here is my new cert” RPC; forking Fed-BioMed is out of scope. Port **50052** is next to gRPC 50051 on purpose (earlier lab default was 9101). Classic overlap renew: while the old leaf is still valid, deliver the new public key over a channel authenticated by that old leaf; the peer registers it; later jobs use the new leaf. One CA root throughout.

## Scope and limits

This is a lab. The researcher, both hospitals and the CA run on one host, on one Docker bridge network. The probe plan in E6 and the port 50052 service exist to measure behaviour, not to be deployed. Details and open questions: [`docs/limitations.md`](docs/limitations.md).

## Cleanup (lab only)

```bash
docker compose -p fedlab_cu down      # keep volumes (CA root stays)
docker compose -p fedlab_cu down -v   # also delete volumes: new CA root on next start_lab.py
```

## Results summary

Answer to the research question (lab evidence in [`docs/findings.md`](docs/findings.md)):

- **Model A (E1):** Native Fed-BioMed certs + OOB peer register + mutual TLS — train OK; wrong training-plan class rejected.
- **Model B (E2):** Private step-ca leaves (~**15 min** TTL) + mTLS — enroll, register (`-ci`), and train OK; live-leaf `step ca renew` works without a new token.
- **After expiry:** `renew` fails; recovery is the normal cold path (new OTT + enroll). Host runners: E2b / E5a / E5b.
- **Mid-job (E2c):** An **already open** training session can continue past leaf expiry (Hospital A finished); a **new** peer connection after expiry does not (Hospital B hung on TRAIN with `certificate has expired`).
- **Contact renew (E3a):** Renew around **T/2**, push the new public leaf to peers over lab HTTPS mTLS **:50052**, then train — OK without cold re-identity. Next job after on-disk renew (E2d) picks up the new cert — OK.
- **Takeaway:** Short-lived hospital leaves + private CA are operable with Fed-BioMed 6.5.1 when renew-at-first-contact (~half life) is in the path; otherwise use standard token re-enroll. A periodic keep-alive / light test job is a reasonable ops idea so renew does not go idle for months.
- **Offline and cold (E5a / E5b):** A hospital offline longer than the TTL, and a cluster where every leaf expired, both recover through the standard cold path (new token, enroll, peer push); training on A and B passed again.
- **Approved plan on the node (E6):** Fed-BioMed checks the plan hash, then runs the source with `exec()` in the node process. The approved probe plan could read the node's TLS key, write the approval database, reach the internet and run code passed in `model_args` (not covered by the hash). An internal network blocked only the internet access.
