# Environment

## Planned / pinned versions

| Component | Version |
|---|---|
| Fed-BioMed images | `fedbiomed/node:6.5.1`, `fedbiomed/researcher:6.5.1` |
| Derived images | `fedlab_cu/node:6.5.1`, `fedlab_cu/researcher:6.5.1` |
| step-ca image | `smallstep/step-ca:0.30.2` |
| step CLI (baked in) | `0.31.0` |
| Docker | 29.8.0 |
| Docker Compose | v5.5.1 |
| Compose project | `fedlab_cu` |

## Resource limits (confirmed)

| Service | CPUs | Memory |
|---|---|---|
| ca | 0.50 | 512 MiB |
| researcher | 2.00 | 4 GiB |
| hospital-a | 1.50 | 3 GiB |
| hospital-b | 1.50 | 3 GiB |

## Ports

| Port | Binding | Purpose |
|---|---|---|
| 18484 | `127.0.0.1` | Researcher Jupyter → container `8888` |
| 18485 | `127.0.0.1` | hospital-a Node GUI → `8484` |
| 18486 | `127.0.0.1` | hospital-b Node GUI → `8484` |
| 50051 | internal only | gRPC researcher (mTLS) |
| 50052 | internal only | Contact-renew peer-cert HTTPS (mTLS); not published to host |
| 9000 | internal only | step-ca |
| 8484 | via 18485 / 18486 | Node GUI (hospitals) |

## Certificate lifetimes (experiments)

| Setting | Value | Where |
|---|---|---|
| Leaf TTL (Model B / E2–E5) | **15 minutes** | step-ca provisioner claims after `step ca init` (Stage 5) |
| Contact renew threshold | ~**T/2** (~7–8 min age) | `scripts/10_contact_renew/` when `FEDLAB_CONTACT_RENEW=1` |
| Native FBM leaves (Model A / E1) | long-lived (Fed-BioMed default) | no step-ca |

Provisioner password: generated into `secrets/password` by `start_lab.py`. Root fingerprint: printed by `start_lab.py`. See `docs/procedures/host-runners.md`.
