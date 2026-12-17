# Stage 4 Report — E1 Model A (native mTLS + OOB)

- Date: 2026-12-03 → 2026-12-04
- OOB artifacts: `oob/outbox/*-public.pem`; exchange log: `oob/log.md` (local, written by `scripts/00_oob/handover.py`)

## What was done

| Step | Result |
|---|---|
| `certificate generate --san researcher.lab --force` | OK; SAN: `0.0.0.0` + `DNS:researcher.lab` |
| OOB: public `.pem` researcher ↔ A ↔ B (`docker cp`, names `*-public.pem`) | OK |
| `certificate register` both sides | OK; `list` shows peers |
| `mutual_authentication = True` (node GUIs + researcher `config.ini`) | OK |
| Researcher restart (loading the new cert / config) | OK — **without** unnecessary `force-recreate` |
| gRPC `:50051` only after Experiment / `run_mnist.py` start | confirmed |
| `status` A/B with live gRPC | **connected**, Identity verified **Yes**, mTLS **On** |
| A→B training on GPU (approved plan) | OK (~10 s / round; whole run ~1–1.25 min with more rounds/epochs) |
| Change to `training_args` (e.g. epochs) | training **accepted** (same plan) |
| Change to the `MnistTrainingPlan` class (e.g. `init_*`) | training **rejected** (plan not approved / not registered) |
| Lab `while True: sleep` after training | only to keep `status` live; then killed — not a production model |

## Acceptance

- [x] OOB cert registration + mutual TLS
- [x] Connection proof: Identity verified Yes, mTLS On
- [x] Training on the approved plan
- [x] Changed plan rejected (class hash)
- [x] Findings Stage 4 / E1 in `docs/findings.md`

## STOP → Stage 5 / E2

Model A closed. Next: private CA (step-ca), leaf TTL **15 min**.
