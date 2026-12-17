# Findings

Experiments and measurements are filled as stages complete. Every claim must cite a log excerpt, command output, or docs link.

## Lab simplifications

- Single Docker host; anyone with Docker access can reach every container.
- Shared host clock (short certificates need NTP in real multi-site deployments).
- No network isolation between hospitals (one bridge).
- Role separation by volumes only.
- Training-plan approval: first approval by hand in the node GUI; host runners and smoke approve through `approve_training_plan.py` (lab shortcut, not a production flow).

## Stage notes

### Stage 3 note

Baseline MNIST without `use_gpu` and without GPU enabled in the hospital GUIs finished (A then B), but the GPU stayed essentially idle — wall-clock ~73 min looked like CPU; logs had no `Using device cuda`. After enabling GPU/gpu_only in the GUI and `training_args.use_gpu=True`, both rounds on A and B ran on `cuda` (~4–5 s per round, full A→B ~20 s). Plan approval only in the GUI; loss is the local training loss (decreasing), not accuracy or a “production-ready model” — Stage 3 only shows that plain federation works before E1/E2. Artifacts: `docs/reports/stage-3-mnist.md`, `docs/reports/artifacts/mnist-gpu-ab-device.txt`, `mnist-gpu-ab.log`.

### Stage 4 / E1 note

After manually exchanging and registering public certificates and enabling mutual TLS, the researcher connects to both hospitals bidirectionally; researcher and node identities verify positively (`connected`, Identity verified Yes, mTLS On). MNIST training ran on both hospitals in sequence. Changing training parameters (e.g. epoch count) does not cause rejection — the plan still matches. Changing the `MnistTrainingPlan` class (e.g. in `init_*`) produces a different plan: training is rejected as unregistered / unapproved — the approve mechanism works. On GPU the full run (both hospitals in sequence, several rounds/epochs) took about 1 min 15 s (on the order of ~10 s per round). Artifacts: `docs/reports/stage-4-e1.md`.

### Stage 5 / E2 note

CA-token enroll + peer registration (`-ci`, because CA certs do not carry FBM IDs) + mTLS training with short-lived leaves all worked. Manual renewal (`step ca renew` + `certificate replace` + OOB `register --upsert` + restart) **succeeded without minting new tokens**; TTL was ~15 min again. Restarting nodes after renew **cleared GPU settings from the GUI**, so the next train went to CPU — the run had to be killed, GPU re-enabled on the nodes, and training restarted. Takeaway: node start configuration should permanently force GPU after restart. Command pack: `docs/reports/stage-5-e2.md` (reproduction section).

### Stage 6+ note (E2c, 2026-12-04)

E2c (long GPU training, **without** in-flight cert renew) showed more than “the session survives expiry”. Hospital A **finished** its rounds even though the leaf expired mid-run (FBM only warned “expires on today”, with no clock time). The script then moved to Hospital B: new `Experiment`, `Sending request TRAIN` — and **hung**. On node B the mTLS handshake to the researcher failed with `CERTIFICATE_VERIFY_FAILED: certificate has expired`. Takeaway: an **already established** session with A can outlive the on-disk file expiry; a **new** connection to B after expiry cannot. Because the lab trains A and B **sequentially** (two separate Experiments), “mid-job survival” on A does not protect starting B. Run artifact: operator log ~15:53Z + `docs/reports/artifacts/` (E2c); earlier A-only hint: `e2c-mid-expiry.log` / `stage-5-e2.md`.

Reproduced on 2026-12-04 from a fresh clone (RTX 4090, 32 epochs × 8 rounds). Leaves expired at 21:09:47–53. Hospital A's rounds 6–8 ran after expiry, and A finished at 21:14:00. Hospital B's TRAIN request at 21:14:00 got no answer for 27 minutes, until the run was stopped. At 21:38 a TLS handshake from hospital-b to `researcher.lab:50051` failed with `certificate has expired`. With the earlier default of 8 epochs, both hospitals finished before expiry (9 minutes), so that run did not test anything; the default is now 32 epochs, and the script prints a verdict line.

**Operational proposal:** before **each** hospital (before each `Experiment`), not only once at script start, check/renew the leaf (contact renew + peer push). With `FEDLAB_SKIP_CONTACT_RENEW=1` (E2c intent) we deliberately skip that and measure the failure. In normal training (`CONTACT_RENEW=1`) use per-hospital preflight. Also: after expiry a researcher stuck on TRAIN leads to long TLS retries on the node — prefer a timeout / loud fail over a silent hang.

### Side observation — node TinyDB after renew-hook restart

`fedbiomed node -p /fbm-node restart` invoked from the renew hook (`renew_hook.py`, `step ca renew --daemon` path) left the node database in a state TinyDB could not parse (`Extra data` on JSON). Fix was manual: repair the JSON file, drop `NodeProcessState`, recreate containers. On the current contact-renew path the renew daemon is off and host runners restart nodes. Evidence: `docs/reports/stage-5-e2.md` (Status table).

### Stage 6+ note (E5a / E5b host runners)

I tested one node offline (E5a) and a cold start of the whole cluster (E5b). After the leaf expired, renew failed. I came back with a new token and enroll. After the peer push, training on A and B passed again. Conclusion: the path after a certificate dies is a standard cold enroll, not a "magic" renew. A hospital offline longer than the TTL looks the same as a cold start for that node.

Run details. E5a: hospital-b offline past leaf TTL → `step ca renew` on B failed as expected → recover B with a new OTT + enroll + peer push; R and A were renewed first so peers stayed valid during the wait. After re-approving the training plan, short train A→B succeeded. E5b: all leaves expired → renew failed → mint + enroll R/A/B + recreate + push → train A→B again OK. Host-runner chain ended with `E5-CHAIN-OK`; CA leaf duration restored to 15m. Artifacts under `docs/reports/artifacts/` for the E5a/E5b / short-train steps.

## Experiments

### E1 — Model A (native mTLS)

| Expected (docs) | Observed | Manual steps | Restarts | Interruption | Notes |
|---|---|---|---|---|---|
| mTLS after OOB + register; train; reject bad plan | connected + Identity Yes + mTLS On; train OK; class change → reject | OOB cp + register + GUI mutual/approve | researcher restart (cert/config) | — | No CA; long TTL (native FBM) |

### E2 — Model B (CA-issued)

| Expected (docs) | Observed | Manual steps | Restarts | Interruption | Notes |
|---|---|---|---|---|---|
| CA enroll + train; TTL 15m | enroll OK; mTLS train OK; manual renew OK without tokens | token OOB, enroll, register `-ci`, renew pack | after replace/renew; GUI GPU reset | — | see `stage-5-e2.md` |

### E2b / E2c / E2d / E3a — contact renew (sub-experiments)

| ID | Expected | Observed | Notes |
|---|---|---|---|
| Push :50052 | HTTPS mTLS + register without OOB | **OK** HTTP 200 (port 50052) | was 9101; same leaf |
| E2b | cold token+enroll | renew+push+restart (leaves still live) / cold after real expiry via runners | full cold after true expiry covered in E5 path |
| E2c | mid-`notAfter` A→B | **A survive** past expiry; **B hang** on TRAIN (`certificate has expired`) | A then B = second Experiment after leaf death; log ~15:53Z |
| Renew after expiry | `step ca renew` without token | **FAIL** (*certificate expired… authorization*) | cold = new token + enroll |
| E2d | next job picks new on-disk cert? | **OK** — no researcher recreate; Identity Yes + train | `e2d-next-job.log`; fingerprint change on disk |
| E3a | T/2 preflight + push + train | **OK** natural T/2 (no FORCE) + train | `e3a-contact-renew.log` |

### E3a — Contact-time renewal (covered above)

See E2b–E3a table. Daemon mid-job renew path is out of scope for this lab.

### E5a / E5b — Offline / cold recovery

| ID | Expected | Observed | Notes |
|---|---|---|---|
| E5a offline hospital-b | stop B > TTL → renew fail → token enroll B | **OK** — renew fail on B; enroll B; train A→B | `exp_e5a_offline_b.py` + short train; `E5-CHAIN-OK` |
| E5b cold-all | all leaves expired → renew fail → enroll R/A/B | **OK** — enroll_all; train A→B | `exp_e5b_cold_all.py` + short train; CA back to 15m |

### E6 — What an approved training plan can do on the node (2026-12-05)

Fed-BioMed's protection against arbitrary researcher code is human review of the plan source plus a hash check. E6 asks what an approved plan gets on the node that runs it.

From the Fed-BioMed 6.5.1 code:
- Node defaults are `training_plan_approval = False` and `allow_default_training_plans = True` (`fedbiomed/node/config.py`). With the defaults a node runs any plan from a researcher that passes mTLS. This lab sets approval on and default plans off.
- The hash is SHA256 of the minified source (`python_minifier`, `node/training_plan_security_manager.py`), so comments and formatting do not change it. Training and model arguments are not hashed; E1 saw the same thing (a changed epoch count is not rejected).
- After the hash check, `import_class_from_spec` runs the source with `exec()` inside the node process (`node/round.py`), as user `fedbiomed`. Module-level code runs at import, before training starts.
- Researcher–node messages use msgpack, not pickle. The plan source is the only way code reaches the node.

Run: `exp_e6_plan_probe.py`, 42 s on the GPU host. The probe plan reports 0/1 values from inside hospital-a.

| | key_readable | db_writable | internet | args_code |
|---|---|---|---|---|
| Run 1, normal network | 1 | 1 | 1 | `run1-open-network` |
| Run 2, hospital-a on an internal network (researcher and CA only) | 1 | 1 | 0 | `run2-isolated` |

- key_readable: the plan opened the node's TLS private key (`/fbm-node/etc/certs/FBM_certificate.key`, mode 0600, owned by `fedbiomed`, the user that runs the plan).
- db_writable: the node database that stores plan approvals is writable by the plan. The probe did not write to it.
- internet: a TCP connection to pypi.org:443 from inside the plan worked on the lab bridge and failed on the internal network (no DNS answer).
- args_code: two different code snippets in `model_args` ran under one approval.
- The approval request also reached hospital-b, because Fed-BioMed sent it to every node holding the MNIST dataset. There the probe stayed Pending; the script deleted it from both nodes at the end.

What follows:
- A review has to look for code that loads more code (`exec`, `eval`, `importlib`, downloads, base64). An approved plan can run code that arrives later in `model_args` or from the network, and the hash still matches. Call this a trampoline plan: the reviewed, hashed source is a thin shell; the real behaviour comes in unhashed arguments or over the wire at run time.
- Closing the node's network (only `researcher:50051` and `ca:9000` reachable) stops direct exfiltration and downloads. It does not protect the key or the approval database, and data can still leave inside model updates or metrics.
- Protecting the key and the database needs the round to run outside the node process: another user or container without access to them, data mounted read-only, no network. That is a change in Fed-BioMed (`Round`), not a configuration setting.

### E6 — plan code and self-renewing certificates (the risk to call out)

This couples E6 with the renewal design (E3a, E2d) and deserves its own note.

The lab's whole point is that certificates renew themselves without a human: at contact time, around half the leaf lifetime, code runs `step ca renew` using the node's current leaf and key, with no token (E3a). That works because the key on disk is enough to prove identity to the CA. E6 shows the same key is readable by the plan code that the researcher sends. The two facts together are the problem:

- A trampoline plan runs as `fedbiomed` and can read `/fbm-node/etc/certs/*.key` (E6, key_readable=1). It can copy the key and the leaf off the node — to the researcher, or, on an open network, to anywhere it can reach.
- Once the key is off the node, the short TTL stops protecting the identity. Whoever holds the copy can keep it alive the same way the lab does: `step ca renew` needs only a live cert and its key, no token, and renew preserves the duration. So an attacker renews before each expiry and holds a valid hospital identity indefinitely. Short-lived leaves raise the renewal cadence for the thief; they do not lock them out.
- The only thing that ends a leaked identity is revocation. step-ca refuses to renew a revoked certificate (`step ca revoke`), so the operator needs that in the runbook and needs to notice the leak first. Not tested in this lab.
- Exfiltrating specifically to the researcher assumes a malicious or compromised researcher, which is an unusual threat model here — the researcher is the comparatively trusted party. The point is not that the researcher is the attacker; it is that the plan runs attacker-controlled code with the node's rights, so it can send the key to any endpoint it can open a socket to. That is why node network isolation is not optional dressing but a core control of federated learning: the node must not keep patient data or its own identity reachable from anything but the researcher and the CA.

Mitigations, in order of what stops the most for the least change:
1. Close the node network to `researcher:50051` + `ca:9000` only (E6 run 2 shows this removes the open-internet path). This is configuration, available today.
2. Static review before approval: an AST scan of the plan that flags `exec`/`eval`/`importlib`/`open` of key paths/`socket`/`base64`, and a diff against the last approved version. A reviewer tool, not a framework change.
3. Keep the renew credential away from the plan: run `step ca renew` from a sidecar or a separate user so the key is not readable inside the training process, and make leak-revocation a standard step.
4. Run the training round outside the node process — separate user or container, no key, no approval DB, data read-only, no network — leaving only the gRPC stream to the researcher. This is the real fix and it is a change in Fed-BioMed (`Round`), proposed as an upstream item / ADR.

## Conclusions

Fed-BioMed 6.5.1 can be run with a private CA (step-ca) and short-lived leaves (~15 min) along a normal PKI procedure: token enroll, mTLS, renew while the cert is still alive, and after expiry the standard cold path (new token + enroll). That is the usual certificate lifecycle — the same kind of work as TLS/HTTPS, just on a short TTL.

A training session **can outlive leaf death** on disk: in E2c Hospital A finished its rounds after the cert expired mid-run (already established connection). Automatic renewal **during the leaf lifetime** also works: contact renew around half TTL (T/2) + pushing the public leaf to peers (lab: HTTPS mTLS :50052) + a following train without cold identity restart (E3a, E2d). When renew is too late or the leaf is already dead, `step ca renew` is not enough — return to token + enroll; the cert lives again (E2b / E5 path).

E5a/E5b confirm the after-death / long-offline case: an offline hospital past TTL cannot renew and must OTT-enroll; when every leaf is dead, the same cold enroll recovers the whole cluster and training resumes.

E6 is about code, but it meets the certificate story at one point. Plan approval pins the source by hash, yet an approved plan runs with the node's rights: it can read the node key, write the approval database and reach the network, and it can run code passed in `model_args` (a trampoline plan). The self-renewing design makes a stolen key worse, not better: `step ca renew` needs only a live cert and its key, so a copied key can be renewed indefinitely until the certificate is revoked — the short TTL just sets the thief's renewal cadence. Node network isolation (researcher and CA only) is therefore a core control, not decoration; it removes the open exfiltration path, and the rest (key and approval DB out of the plan's reach) needs the training round to run outside the node process. See the E6 note above.

Lab design takeaway: **renew at first contact around half the leaf lifetime** makes sense and can be demonstrated end-to-end. Product/ops may want a keep-alive (light test train or a reminder every few months) so the renew path does not go idle between real jobs.

Evidence: tables E1–E6 above; reports `docs/reports/stage-4-e1.md`, `docs/reports/stage-5-e2.md`; artifacts under `docs/reports/artifacts/`.
