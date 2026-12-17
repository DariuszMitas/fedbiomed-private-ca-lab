# Stage 5 Report — E2 Model B (step-ca, TTL 15 min)

- Date: 2026-12-04
- Fingerprint root: `1206dab22def95624ee3d62be15177a1e13e269ab1097be3767e6d0f82859673`
- Passwords: provisioner `admin`; the password is generated locally (`secrets/password`). The first CA of this run was initialized by hand.
- IDs (for `certificate register -ci`; **historical for this run** — they change after `reset_lab_baseline`):  
  - Researcher: `RESEARCHER_281e6f53-f543-4666-b051-5a793c113be8`  
  - Hospital A: `NODE_870aa479-6d1f-4c80-ac63-a39a5ab443fa`  
  - Hospital B: `NODE_454ede5a-af4a-4b62-918a-9d212e5cb31f`

## Status

| Step | State |
|---|---|
| Stage 4 / E1 closed | OK |
| `step ca init` + default entrypoint + `secrets/password` | OK; CA `:9000` |
| claims TTL 15m | OK |
| OOB tokens → enroll (`enroll.py`) researcher + A + B | OK; leaf ~15 min |
| Register peer (`--upsert` + `-ci`, because the CA CN has no FBM id) | OK |
| Restart + training on CA certs | OK (mTLS); GPU from GUI |
| **Manual renewal** (`step ca renew`, no new tokens) | **OK** — new `notAfter` ~+15 min (e.g. → `12:03:40Z`) |
| Restart after renew | required; **resets GPU in the GUI** → the next TRAIN ran on CPU until GPU was re-enabled |
| Automatic `renew --daemon` | daemon OK; hook failed (`usage:`) → **fixed** `renew_loop.py` (`--exec=python3 hook crt key`); one-shot renew+hook OK |
| GPU by default on nodes | Compose: `FBM_NODE_START_OPTIONS: "--gpu-only --gpu-num 0"` (A/B) |
| TinyDB `Extra data` on `node restart` in the hook | JSON repair + drop `NodeProcessState`; containers recreated |

## Operational note (GPU)

`gpus: all` in Compose only exposes the card. GPU use in FBM is controlled by node start flags / the GUI (`--gpu` / `--gpu-only`). After node restarts the GUI settings are lost → it is worth starting permanently with `--gpu-only --gpu-num 0`.

## Manual renewal — reproduction (works without new tokens)

Requires a prior enroll (`STEPPATH` bootstrap + existing `me.crt` / `me.key`).

```bash
export LAB_DIR="$PWD"
cd "$LAB_DIR"

# 1) RENEW leaf
docker exec -u fedbiomed -e STEPPATH=/fbm-researcher/step fedlab_cu-researcher \
  step ca renew /fbm-researcher/pki/me.crt /fbm-researcher/pki/me.key --force

docker exec -u fedbiomed -e STEPPATH=/fbm-node/step fedlab_cu-hospital-a \
  step ca renew /fbm-node/pki/me.crt /fbm-node/pki/me.key --force

docker exec -u fedbiomed -e STEPPATH=/fbm-node/step fedlab_cu-hospital-b \
  step ca renew /fbm-node/pki/me.crt /fbm-node/pki/me.key --force

docker exec -u fedbiomed fedlab_cu-researcher \
  openssl x509 -in /fbm-researcher/pki/me.crt -noout -dates
docker exec -u fedbiomed fedlab_cu-hospital-a \
  openssl x509 -in /fbm-node/pki/me.crt -noout -dates
docker exec -u fedbiomed fedlab_cu-hospital-b \
  openssl x509 -in /fbm-node/pki/me.crt -noout -dates

# 2) Load into Fed-BioMed
docker exec -u fedbiomed fedlab_cu-researcher \
  fedbiomed researcher -p /fbm-researcher certificate replace --force \
  --public-key /fbm-researcher/pki/me.crt \
  --private-key /fbm-researcher/pki/me.key

docker exec -u fedbiomed fedlab_cu-hospital-a \
  fedbiomed node -p /fbm-node certificate replace --force \
  --public-key /fbm-node/pki/me.crt \
  --private-key /fbm-node/pki/me.key

docker exec -u fedbiomed fedlab_cu-hospital-b \
  fedbiomed node -p /fbm-node certificate replace --force \
  --public-key /fbm-node/pki/me.crt \
  --private-key /fbm-node/pki/me.key

# 3) OOB public + register
mkdir -p oob/outbox
docker cp fedlab_cu-researcher:/fbm-researcher/pki/me.crt "$LAB_DIR/oob/outbox/researcher-ca-public.crt"
docker cp fedlab_cu-hospital-a:/fbm-node/pki/me.crt "$LAB_DIR/oob/outbox/hospital-a-ca-public.crt"
docker cp fedlab_cu-hospital-b:/fbm-node/pki/me.crt "$LAB_DIR/oob/outbox/hospital-b-ca-public.crt"

docker cp "$LAB_DIR/oob/outbox/researcher-ca-public.crt" fedlab_cu-hospital-a:/fbm-node/pki/inbox/
docker cp "$LAB_DIR/oob/outbox/researcher-ca-public.crt" fedlab_cu-hospital-b:/fbm-node/pki/inbox/
docker cp "$LAB_DIR/oob/outbox/hospital-a-ca-public.crt" fedlab_cu-researcher:/fbm-researcher/pki/inbox/
docker cp "$LAB_DIR/oob/outbox/hospital-b-ca-public.crt" fedlab_cu-researcher:/fbm-researcher/pki/inbox/

docker exec -u root fedlab_cu-hospital-a chown -R fedbiomed:fedbiomed /fbm-node/pki
docker exec -u root fedlab_cu-hospital-b chown -R fedbiomed:fedbiomed /fbm-node/pki
docker exec -u root fedlab_cu-researcher chown -R fedbiomed:fedbiomed /fbm-researcher/pki

docker exec -u fedbiomed fedlab_cu-hospital-a \
  fedbiomed node -p /fbm-node certificate register --upsert \
  -pk /fbm-node/pki/inbox/researcher-ca-public.crt \
  -ci RESEARCHER_281e6f53-f543-4666-b051-5a793c113be8

docker exec -u fedbiomed fedlab_cu-hospital-b \
  fedbiomed node -p /fbm-node certificate register --upsert \
  -pk /fbm-node/pki/inbox/researcher-ca-public.crt \
  -ci RESEARCHER_281e6f53-f543-4666-b051-5a793c113be8

docker exec -u fedbiomed fedlab_cu-researcher \
  fedbiomed researcher -p /fbm-researcher certificate register --upsert \
  -pk /fbm-researcher/pki/inbox/hospital-a-ca-public.crt \
  -ci NODE_870aa479-6d1f-4c80-ac63-a39a5ab443fa

docker exec -u fedbiomed fedlab_cu-researcher \
  fedbiomed researcher -p /fbm-researcher certificate register --upsert \
  -pk /fbm-researcher/pki/inbox/hospital-b-ca-public.crt \
  -ci NODE_454ede5a-af4a-4b62-918a-9d212e5cb31f

# 4) Restart (loads the certs) — then re-enable GPU in the GUI again or start with --gpu-only
docker compose -p fedlab_cu -f compose.yaml restart researcher hospital-a hospital-b
```

## Stuck at (if negative)

*(empty — manual renew OK)*

## E2b / E2c / E2d / E3a — contact renew

Disclosure of port **50052** (next to gRPC 50051; temporarily 9101 earlier): `README.md`.  
Scripts: `scripts/00_oob/`, `scripts/10_contact_renew/`, `scripts/20_background/` (daemon off when `FEDLAB_CONTACT_RENEW=1`).

### How this run was started (2026-12-04)

```bash
export LAB_DIR="$PWD"
cd "$LAB_DIR"

# 1) Rebuild + recreate (daemon off, ingest :50052 on)
docker compose -p fedlab_cu -f compose.yaml build researcher hospital-a hospital-b
docker compose -p fedlab_cu -f compose.yaml up -d researcher hospital-a hospital-b

# 2) Fresh leaves without new tokens + replace
docker exec -u fedbiomed -e STEPPATH=/fbm-researcher/step fedlab_cu-researcher \
  step ca renew /fbm-researcher/pki/me.crt /fbm-researcher/pki/me.key --force
# likewise for hospital-a / hospital-b (STEPPATH=/fbm-node/step, paths /fbm-node/pki/…)
# then certificate replace --force on R/A/B

# 3) Peer registration OVER THE NETWORK (HTTPS mTLS, same leaf CRT/KEY) — no docker cp
docker exec -u fedbiomed fedlab_cu-researcher \
  python3 /opt/fedlab/scripts/10_contact_renew/cert_push.py   # → A i B, HTTP 200
docker exec -u fedbiomed fedlab_cu-hospital-a \
  python3 /opt/fedlab/scripts/10_contact_renew/cert_push.py   # → R, HTTP 200
docker exec -u fedbiomed fedlab_cu-hospital-b \
  python3 /opt/fedlab/scripts/10_contact_renew/cert_push.py

# 4) Restart so FBM loads the new files
docker compose -p fedlab_cu -f compose.yaml restart researcher hospital-a hospital-b

# 5) E2c — long job WITHOUT renew (we measure notAfter mid-session)
docker cp researcher/run_mnist.py fedlab_cu-researcher:/tmp/run_mnist.py
docker exec -u fedbiomed \
  -e FEDLAB_SKIP_CONTACT_RENEW=1 \
  -e FEDLAB_MNIST_USE_GPU=0 \
  -e FEDLAB_MNIST_EPOCHS=30 \
  -e FEDLAB_MNIST_ROUNDS=40 \
  fedlab_cu-researcher python /tmp/run_mnist.py \
  2>&1 | tee docs/reports/artifacts/e2c-mid-expiry.log
```

Live log: `tail -f docs/reports/artifacts/e2c-mid-expiry.log`

### Results (observations — to be filled in live)

| ID | State | Evidence / note |
|---|---|---|
| **Push mTLS :50052** | **OK** | `cert_push` → HTTP 200; port changed from 9101 → **50052** |
| **E2b** cold/short train | **OK** (14:06Z) | enroll+push+restart; `e2b-short-train.log`: Identity verified A/B; 1×1 GPU A→B Finished (~30 s) |
| **E2c** mid-expiry | **OK (survive)** | start ~13:24:49Z; `notAfter=13:38:47Z`; after expiry A still running (Round ~10–12+); killed ~13:50Z on request (40×30 too long on GPU) |
| **E2c / GPU** | observation | `use_gpu=False` in Experiment, but node runs `--gpu-only` → *Node enforces model training on GPU…* |
| **Renew after expiry** | **FAIL** | `step ca renew` → *certificate expired… lacked necessary authorization* — after `notAfter` a **new token + enroll** is needed, not renew |
| **E2d** next job w/o recreate R | **OK** | renew+replace (fp `97E7…`→`8F5E…`, `notAfter`→14:22Z); push 200; **researcher StartedAt unchanged** `13:57:16Z`; 2nd job Identity Yes + Finished A/B (`e2d-next-job.log`) — a new Experiment process picks up the cert from disk |
| **E3a** contact T/2 | **OK** | **without** `FEDLAB_CONTACT_RENEW_FORCE`; natural threshold (`age >= T/2` → renew+push :50052); then below T/2 → push only; train Finished A/B (`e3a-*.log`). First train after renew: FB411 (nodes not ready) — retry OK |

### Operational note (CPU vs gpu-only)

`FEDLAB_MNIST_USE_GPU=0` / `training_args.use_gpu=False` alone is **not enough** when `FBM_NODE_START_OPTIONS=--gpu-only`. For real CPU training: temporarily remove gpu-only from the node start options.
