# Stage 3 Report — plain federation MNIST

- Date / time: 2026-12-03
- Command log: `docs/reports/artifacts/stage3-commands.log`
- Full A→B log: `docs/reports/artifacts/mnist-seq-ab.log`
- Run summary: `docs/reports/artifacts/stage3-mnist-run.txt`

| Action | Result |
|---|---|
| Fix to `run_mnist.py`: class `MnistTrainingPlan` (+ `training_step`) | OK |
| Compose security: `APPROVAL=True`, `ALLOW_DEFAULT=False` | OK |
| GUI admin user created on A and B | OK |
| Approve of plans (hash `228a8462` A, `11a71c50` B) | OK 15:29Z |
| GPU: RTX 4090, `torch.cuda` True on A/B | OK (after host reboot) |
| Sequence A then B (avoids contention on 1×GPU) | OK |
| Hospital_A: 2 rounds, 15:29:55 → 16:05:37 (~36 min) | OK; loss 2.33 → 0.044 |
| Hospital_B: 2 rounds, 16:05:37 → 16:42:27 (~37 min) | OK; loss 2.31 → 0.015 |
| `Experiment finished (A then B)` | OK; process holds gRPC `:50051` |

## GUI

| Node | URL | Login |
|---|---|---|
| hospital-a | http://127.0.0.1:18485 | lab admin user (local only) |
| hospital-b | http://127.0.0.1:18486 | same |

## GPU (after CPU baseline)

- `training_args.use_gpu=True` + GUI A/B: GPU + gpu_only.
- Probe A (~16:58Z): ~10 s / 2 rounds; `hospital-a-gpu-device.txt`.
- Full A→B GPU (~17:01:17→17:01:37Z, **~20 s**): both sides `Using device cuda` (~4.5–5.1 s/round). Logs: `mnist-gpu-ab.log`, `mnist-gpu-ab-device.txt`, `stage-3-gpu-ab-*`.
- Warning `Bad GPU number 1` → fallback to the default GPU (works).

## Acceptance

- [x] Plan Approved (GUI)
- [x] Baseline A→B (~73 min, GPU idle / without `use_gpu`)
- [x] GPU A→B on `cuda` (~20 s)
- [x] Logs + Stage 3 findings

## STOP

Stage 3 closed (baseline + GPU). Next: E1, only after a deliberate start.
